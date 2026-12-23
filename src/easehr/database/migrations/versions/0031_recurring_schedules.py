"""Preview weekly plans, then recheck and publish them in one transaction."""

from alembic import op

revision = "0031_recurring_schedules"
down_revision = "0030_work_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.schedule_holidays(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            day date NOT NULL, version integer NOT NULL, closed boolean NOT NULL,
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,day,version))
    """)
    op.execute("ALTER TABLE public.schedule_holidays ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.schedule_holidays FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.calendar_day(org uuid,d date)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('day',d,'closed',coalesce(h.closed,false),'version',coalesce(h.version,0),
                'policy',coalesce(d=ANY(p.holidays),false))
            FROM (SELECT 1) seed
            LEFT JOIN LATERAL (SELECT closed,version FROM public.schedule_holidays
                WHERE organisation_id=org AND day=d ORDER BY version DESC LIMIT 1) h ON true
            LEFT JOIN LATERAL (SELECT holidays FROM public.leave_policies
                WHERE organisation_id=org AND year=extract(year FROM d) ORDER BY version DESC LIMIT 1) p ON true
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.calendar_day(uuid,date) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.is_holiday(org uuid,d date) RETURNS boolean LANGUAGE sql STABLE
        SET search_path=pg_catalog,pg_temp AS $$
            SELECT (info->>'closed')::boolean OR (info->>'policy')::boolean
            FROM (SELECT public.calendar_day(org,d) AS info) c
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.is_holiday(uuid,date) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.schedule_day(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; editing boolean; target uuid:=(input->>'member_id')::uuid; badge uuid;
            first_day date:=(input->>'first')::date; chosen date:=(input->>'day')::date;
            starts_at timestamptz:=(input->>'begins')::timestamptz;
            ends_at timestamptz:=(input->>'finishes')::timestamptz;
            prior public.schedule_events%ROWTYPE; access_rev integer; rows_json jsonb;
            place text:=input->>'site'; tz text:=input->>'zone'; mode text:=input->>'kind';
        BEGIN
            IF step IS NULL OR step NOT IN ('view','plan','clear','check') THEN RETURN NULL; END IF;
            IF step IN ('plan','clear') THEN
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
                    OR (step<>'check' AND (coalesce(prior.version,0) IS DISTINCT FROM (input->>'version')::integer
                        OR prior.begins<=clock_timestamp())) THEN RETURN NULL; END IF;
                IF step='check' AND prior.begins IS NOT NULL THEN
                    RETURN jsonb_build_object('status','Existing plan'); END IF;
                IF step='clear' THEN
                    IF prior.begins IS NULL THEN RETURN NULL; END IF;
                    mode:='clear';
                ELSE
                    IF step='check' AND input ? 'invalid' THEN
                        RETURN jsonb_build_object('status','Clock change'); END IF;
                    IF step='check' AND starts_at<=clock_timestamp() THEN
                        RETURN jsonb_build_object('status','Already started'); END IF;
                    IF starts_at IS NULL OR ends_at IS NULL OR starts_at<=clock_timestamp()
                        OR starts_at>=ends_at OR (starts_at AT TIME ZONE tz)::date<>chosen THEN RETURN NULL; END IF;
                    IF mode<>'rest' AND (public.is_holiday(org,chosen) OR
                            public.is_holiday(org,((ends_at-interval '1 microsecond') AT TIME ZONE tz)::date)) THEN
                        IF step='check' THEN RETURN jsonb_build_object('status','Skip holiday'); END IF;
                        RETURN NULL;
                    END IF;
                    IF EXISTS(SELECT FROM (
                        SELECT DISTINCT ON(day) begins,finishes FROM public.schedule_events
                        WHERE organisation_id=org AND member_id=target AND day<>chosen
                        AND day BETWEEN chosen-3 AND chosen+3 ORDER BY day,version DESC
                    ) other WHERE other.begins<ends_at AND other.finishes>starts_at) THEN
                        IF step='check' THEN RETURN jsonb_build_object('status','Overlapping shift'); END IF;
                        RETURN NULL;
                    END IF;
                    IF mode<>'rest' AND EXISTS(SELECT FROM public.leave_requests r
                        WHERE r.organisation_id=org AND r.member_id=target AND r.state='approved'
                        AND r.starts::timestamp AT TIME ZONE 'UTC'<ends_at
                        AND (r.ends+1)::timestamp AT TIME ZONE 'UTC'>starts_at) THEN
                        IF step='check' THEN RETURN jsonb_build_object('status','Approved leave'); END IF;
                        RETURN NULL;
                    END IF;
                    IF mode='onsite' THEN
                        SELECT g.version INTO access_rev FROM (
                            SELECT * FROM public.site_access_events WHERE organisation_id=org AND member_id=target
                                AND code=place ORDER BY version DESC LIMIT 1
                        ) g JOIN public.locations l ON l.organisation_id=org AND l.code=g.code AND l.active
                            AND l.version=g.site_version AND l.zone=tz
                            WHERE g.epoch=badge AND (g.until_date+1)::timestamp AT TIME ZONE 'UTC'>=ends_at;
                        IF NOT FOUND THEN
                            IF step='check' THEN RETURN jsonb_build_object('status','Check site access or zone'); END IF;
                            RETURN NULL;
                        END IF;
                    END IF;
                    IF step='check' THEN
                        RETURN jsonb_build_object('status','Ready','version',coalesce(prior.version,0),'grant',access_rev);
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
                OR (e.kind NOT IN ('rest','clear') AND (public.is_holiday(org,e.day)
                    OR public.is_holiday(org,((e.finishes-interval '1 microsecond') AT TIME ZONE e.zone)::date)))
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
        "REVOKE ALL ON FUNCTION public.schedule_day(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION public.work_schedule(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; chosen date:=(input->>'day')::date; first_day date:=(input->>'first')::date;
            cal jsonb; result jsonb; entry jsonb; candidate jsonb; checked jsonb; token text;
            report jsonb:='[]'::jsonb; plans jsonb:='[]'::jsonb; blocked boolean:=false;
        BEGIN
            IF step IN ('holiday','publish','plan','clear') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            IF step IN ('calendar','holiday') THEN
                SELECT m.user_id INTO person FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                    JOIN public.users u ON u.id=m.user_id WHERE m.organisation_id=org AND m.role='hr'
                    AND NOT m.suspended AND m.terminated_at IS NULL AND s.id=sid AND s.bound_pair
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                    AND s.created_at>clock_timestamp()-interval '5 minutes' AND s.last_seen>clock_timestamp()-interval '15 minutes'
                    AND EXISTS(SELECT FROM public.memberships o JOIN public.users a ON a.id=o.user_id
                        WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended AND o.terminated_at IS NULL
                        AND a.disabled_at IS NULL AND a.email_verified_at IS NOT NULL) FOR SHARE OF m,u;
                IF NOT FOUND OR chosen IS NULL THEN RETURN NULL; END IF;
                cal:=public.calendar_day(org,chosen);
                IF step='holiday' THEN
                    IF chosen<=(clock_timestamp() AT TIME ZONE 'UTC')::date
                        OR cal->'version' IS DISTINCT FROM input->'version'
                        OR cal->'closed'=input->'closed' THEN RETURN NULL; END IF;
                    INSERT INTO public.schedule_holidays(organisation_id,day,version,closed,actor)
                        VALUES(org,chosen,(cal->>'version')::integer+1,(input->>'closed')::boolean,person);
                    cal:=public.calendar_day(org,chosen);
                END IF;
                RETURN cal;
            ELSIF step IN ('preview','publish') THEN
                IF coalesce(jsonb_array_length(input->'rows'),0) NOT BETWEEN 2 AND 12 THEN RETURN NULL; END IF;
                FOR entry IN SELECT value FROM jsonb_array_elements(input->'rows') LOOP
                    candidate:=(input-'rows'-'snapshot')||entry||jsonb_build_object('first',entry->>'day');
                    checked:=public.schedule_day(sid,org,'check',candidate);
                    IF checked IS NULL THEN RETURN NULL; END IF;
                    report:=report||jsonb_build_array(checked||jsonb_build_object('day',entry->>'day'));
                    IF checked->>'status'='Ready' THEN
                        plans:=plans||jsonb_build_array(candidate||jsonb_build_object('version',checked->'version'));
                    ELSIF checked->>'status'<>'Skip holiday' THEN blocked:=true; END IF;
                END LOOP;
                token:=jsonb_build_array(org,input-'snapshot',report)::text;
                IF step='preview' THEN
                    RETURN jsonb_build_object('rows',report,'snapshot',CASE WHEN NOT blocked AND plans<>'[]'::jsonb THEN token END);
                END IF;
                IF blocked OR plans='[]'::jsonb OR token IS DISTINCT FROM input->>'snapshot' THEN RETURN NULL; END IF;
                FOR candidate IN SELECT value FROM jsonb_array_elements(plans) LOOP
                    IF public.schedule_day(sid,org,'plan',candidate) IS NULL THEN RAISE SQLSTATE 'P0031'; END IF;
                END LOOP;
                result:=public.schedule_day(sid,org,'view',input);
                IF result IS NULL THEN RAISE SQLSTATE 'P0031'; END IF;
                result:=result||jsonb_build_object('published',jsonb_array_length(plans));
            ELSIF step IN ('view','plan','clear') THEN
                result:=public.schedule_day(sid,org,step,input);
                IF result IS NULL THEN RETURN NULL; END IF;
            ELSE RETURN NULL;
            END IF;
            SELECT jsonb_agg(first_day+i ORDER BY i) INTO cal FROM generate_series(0,6) i
                WHERE public.is_holiday(org,first_day+i);
            RETURN result||CASE WHEN cal IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('holidays',cal) END;
        EXCEPTION WHEN SQLSTATE 'P0031' THEN RETURN NULL;
        END $$
    """)


def downgrade() -> None:
    raise RuntimeError("Preserve calendar history with a reviewed forward migration.")
