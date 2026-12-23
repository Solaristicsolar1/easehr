"""Employee plans are independent of attendance enforcement."""

from alembic import op

revision = "0030_work_schedules"
down_revision = "0029_geofences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.schedule_events(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, day date NOT NULL, version integer NOT NULL,
            epoch uuid NOT NULL, kind text NOT NULL CHECK(kind IN ('onsite','remote','rest','clear')),
            zone text, begins timestamptz, finishes timestamptz, site varchar(32) COLLATE "C",
            grant_version integer, actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,day,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            FOREIGN KEY(organisation_id,member_id,site,grant_version)
                REFERENCES public.site_access_events(organisation_id,member_id,code,version),
            CHECK((kind='onsite')=(site IS NOT NULL)),CHECK((site IS NULL)=(grant_version IS NULL)),
            CHECK((kind='clear')=(begins IS NULL)),CHECK((begins IS NULL)=(finishes IS NULL)),
            CHECK((begins IS NULL)=(zone IS NULL)),CHECK(begins<finishes))
    """)
    op.execute("ALTER TABLE public.schedule_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.schedule_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.work_schedule(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; editing boolean; target uuid:=(input->>'member_id')::uuid; badge uuid;
            first_day date:=(input->>'first')::date; chosen date:=(input->>'day')::date;
            starts_at timestamptz:=(input->>'begins')::timestamptz;
            ends_at timestamptz:=(input->>'finishes')::timestamptz;
            prior public.schedule_events%ROWTYPE; access_rev integer; rows_json jsonb;
            place text:=input->>'site'; tz text:=input->>'zone'; mode text:=input->>'kind';
        BEGIN
            IF step IS NULL OR step NOT IN ('view','plan','clear') THEN RETURN NULL; END IF;
            IF step<>'view' THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT m.user_id,m.role='hr',coalesce(target,m.id) INTO person,editing,target
                FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id WHERE s.id=sid
                AND s.created_at>clock_timestamp()-interval '5 minutes' AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND m.organisation_id=org AND NOT m.suspended AND m.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND ((m.role='employee' AND step='view' AND (target IS NULL OR target=m.id))
                    OR (m.role='hr' AND s.bound_pair)) FOR SHARE OF m,u;
            IF NOT FOUND OR NOT EXISTS(SELECT FROM public.memberships o JOIN public.users u ON u.id=o.user_id
                WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended AND o.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL) THEN RETURN NULL; END IF;
            SELECT m.site_epoch INTO badge FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.id=target AND m.role='employee' AND NOT m.suspended
                AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step<>'view' THEN
                SELECT * INTO prior FROM public.schedule_events WHERE organisation_id=org AND member_id=target
                    AND day=chosen ORDER BY version DESC LIMIT 1;
                IF NOT editing OR chosen IS NULL OR chosen NOT BETWEEN first_day AND first_day+6
                    OR badge IS DISTINCT FROM (input->>'epoch')::uuid
                    OR coalesce(prior.version,0) IS DISTINCT FROM (input->>'version')::integer
                    OR prior.begins<=clock_timestamp() THEN RETURN NULL; END IF;
                IF step='clear' THEN
                    IF prior.begins IS NULL THEN RETURN NULL; END IF;
                    mode:='clear';
                ELSE
                    IF starts_at IS NULL OR ends_at IS NULL OR starts_at<=clock_timestamp()
                        OR starts_at>=ends_at OR (starts_at AT TIME ZONE tz)::date<>chosen THEN RETURN NULL; END IF;
                    IF EXISTS(SELECT FROM (
                        SELECT DISTINCT ON(day) begins,finishes FROM public.schedule_events
                        WHERE organisation_id=org AND member_id=target AND day<>chosen
                        AND day BETWEEN chosen-3 AND chosen+3 ORDER BY day,version DESC
                    ) other WHERE other.begins<ends_at AND other.finishes>starts_at) THEN RETURN NULL; END IF;
                    IF mode<>'rest' AND EXISTS(SELECT FROM public.leave_requests r
                        WHERE r.organisation_id=org AND r.member_id=target AND r.state='approved'
                        AND r.starts::timestamp AT TIME ZONE 'UTC'<ends_at
                        AND (r.ends+1)::timestamp AT TIME ZONE 'UTC'>starts_at) THEN RETURN NULL; END IF;
                    IF mode='onsite' THEN
                        SELECT g.version INTO access_rev FROM (
                            SELECT * FROM public.site_access_events WHERE organisation_id=org AND member_id=target
                                AND code=place ORDER BY version DESC LIMIT 1
                        ) g JOIN public.locations l ON l.organisation_id=org AND l.code=g.code AND l.active
                            AND l.version=g.site_version AND l.zone=tz
                            WHERE g.epoch=badge AND (g.until_date+1)::timestamp AT TIME ZONE 'UTC'>=ends_at;
                        IF NOT FOUND THEN RETURN NULL; END IF;
                    END IF;
                END IF;
                INSERT INTO public.schedule_events(organisation_id,member_id,day,version,epoch,kind,zone,
                    begins,finishes,site,grant_version,actor)
                    VALUES(org,target,chosen,coalesce(prior.version,0)+1,badge,mode,tz,
                        starts_at,ends_at,place,access_rev,person);
            END IF;
            WITH latest AS (
                SELECT DISTINCT ON(day) * FROM public.schedule_events WHERE organisation_id=org
                    AND member_id=target AND day BETWEEN first_day AND first_day+6 ORDER BY day,version DESC
            )
            SELECT coalesce(jsonb_agg(jsonb_build_object('day',e.day,'version',e.version,'kind',e.kind,
                'site',e.site,'zone',e.zone,'start',to_char(e.begins AT TIME ZONE e.zone,'HH24:MI'),
                'end',to_char(e.finishes AT TIME ZONE e.zone,'HH24:MI'),
                'minutes',extract(epoch FROM e.finishes-e.begins)/60,
                'review',CASE WHEN e.kind='clear' THEN false ELSE e.epoch<>badge
                OR (e.kind<>'rest' AND EXISTS(SELECT FROM public.leave_requests r WHERE r.organisation_id=org
                    AND r.member_id=target AND r.state='approved' AND r.starts::timestamp AT TIME ZONE 'UTC'<e.finishes
                    AND (r.ends+1)::timestamp AT TIME ZONE 'UTC'>e.begins))
                OR (e.kind='onsite' AND NOT EXISTS(SELECT FROM public.site_access_events g JOIN public.locations l
                    ON l.organisation_id=org AND l.code=g.code AND l.active AND l.version=g.site_version
                    WHERE g.organisation_id=org AND g.member_id=target AND g.code=e.site
                    AND g.version=e.grant_version AND NOT EXISTS(SELECT FROM public.site_access_events newer
                        WHERE newer.organisation_id=org AND newer.member_id=target AND newer.code=g.code
                        AND newer.version>g.version))) END) ORDER BY e.day),'[]'::jsonb)
                INTO rows_json FROM latest e;
            RETURN jsonb_build_object('days',rows_json) ||
                CASE WHEN editing THEN jsonb_build_object('epoch',badge) ELSE '{}'::jsonb END;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve schedule history with a reviewed forward migration.")
