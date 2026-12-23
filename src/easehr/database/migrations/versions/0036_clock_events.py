"""Online practice clock. Preserve server decisions without employee coordinates."""

from alembic import op

revision = "0036_clock_events"
down_revision = "0035_attendance_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.login_sessions ADD COLUMN clock_proof jsonb")
    op.execute("GRANT UPDATE(clock_proof) ON public.login_sessions TO easehr_mfa")
    op.execute("""
        CREATE TABLE public.clock_events(
            organisation_id uuid NOT NULL,member_id uuid NOT NULL,version integer NOT NULL CHECK(version>0),
            direction text NOT NULL CHECK(direction=CASE WHEN version%2=1 THEN 'in' ELSE 'out' END),
            context jsonb NOT NULL,recorded_at timestamptz NOT NULL,
            PRIMARY KEY(organisation_id,member_id,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.clock_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.clock_events FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.clock_history(sid uuid,org uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET timezone='UTC' AS $$
        DECLARE rows_json jsonb;
        BEGIN
            IF public.attendance_key(sid,org,'view',NULL,NULL,NULL) IS NULL THEN RETURN NULL; END IF;
            SELECT coalesce(jsonb_agg(jsonb_build_object('direction',e.direction,'at',e.recorded_at)
                ORDER BY e.version DESC),'[]') INTO rows_json FROM (
                SELECT c.version,c.direction,c.recorded_at FROM public.clock_events c
                JOIN public.memberships m ON m.organisation_id=c.organisation_id AND m.id=c.member_id
                JOIN public.login_sessions s ON s.user_id=m.user_id
                WHERE s.id=sid AND c.organisation_id=org AND m.role='employee'
                ORDER BY c.version DESC LIMIT 10
            ) e;
            RETURN jsonb_build_object('events',rows_json);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.clock_history(uuid,uuid) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.clock_history(uuid,uuid) TO easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.clock_inside(org uuid,place text,point jsonb)
        RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            WITH defaults AS (
                SELECT * FROM public.geofence_events WHERE organisation_id=org AND code IS NULL
                ORDER BY version DESC LIMIT 1
            ), latest AS (
                SELECT DISTINCT ON(code) * FROM public.geofence_events
                WHERE organisation_id=org AND code IS NOT NULL ORDER BY code,version DESC
            ), distances AS (
                SELECT e.code,coalesce(e.radius,d.radius) AS radius,coalesce(e.accuracy,d.accuracy) AS accuracy,
                    (point->>'error')::float8 AS margin,
                    12742000*asin(sqrt(least(1,
                        sin(radians(e.latitude-(point->>'latitude')::float8)/2)^2+
                        cos(radians(e.latitude))*cos(radians((point->>'latitude')::float8))*
                        sin(radians(e.longitude-(point->>'longitude')::float8)/2)^2))) AS metres
                FROM latest e JOIN public.locations l ON l.organisation_id=org AND l.code=e.code
                    AND l.active AND l.version=e.site_version CROSS JOIN defaults d WHERE e.enabled AND d.enabled
            )
            SELECT count(*)=1 AND bool_and(code=place AND margin>0 AND margin<=accuracy AND metres+margin<radius)
            FROM distances WHERE metres-margin<=radius
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.clock_inside(uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.work_clock(sid uuid,org uuid,expected jsonb,point jsonb,deadline timestamptz)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET timezone='UTC' AS $$
        DECLARE
            worker public.memberships%ROWTYPE; prior public.clock_events%ROWTYPE;
            shift public.schedule_events%ROWTYPE; duty public.official_duties%ROWTYPE;
            agreement public.worker_agreements%ROWTYPE; setup jsonb; approval jsonb;
            moment timestamptz; direction_now text; mode text; zone_name text;
            fence boolean:=false; fence_rev integer; plan jsonb; rev integer;
        BEGIN
            -- Serialise the write with policy, key and schedule changes.
            IF expected IS NOT NULL THEN PERFORM FROM public.organisations WHERE id=org FOR UPDATE; END IF;
            approval:=public.attendance_key(sid,org,'view',NULL,NULL,NULL);
            IF approval IS NULL OR approval->>'state'<>'approved' OR approval->>'current_key'<>'true'
                THEN RETURN NULL; END IF;
            setup:=public.attendance_setup(sid,org,'view',NULL,NULL,NULL,NULL,NULL,NULL);
            SELECT m.* INTO worker FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                WHERE m.organisation_id=org AND s.id=sid AND m.role='employee' AND NOT m.suspended
                AND m.terminated_at IS NULL FOR SHARE OF m;
            IF NOT FOUND OR setup IS NULL OR setup->>'mode'='off' OR setup->>'review' IS DISTINCT FROM 'false'
                OR setup->>'arrangement'='exempt' THEN RETURN NULL; END IF;
            SELECT * INTO prior FROM public.clock_events WHERE organisation_id=org AND member_id=worker.id
                ORDER BY version DESC LIMIT 1;
            rev:=coalesce(prior.version,0);
            moment:=clock_timestamp();
            IF prior.recorded_at>=moment THEN RETURN NULL; END IF;
            IF prior.direction='in' THEN
                -- Closing a session must not require still being on shift or at the site.
                direction_now:='out'; mode:=prior.context->>'kind'; zone_name:=prior.context->>'zone';
            ELSE
                direction_now:='in';
                SELECT * INTO shift FROM (
                    SELECT DISTINCT ON(day) * FROM public.schedule_events WHERE organisation_id=org
                    AND member_id=worker.id AND day BETWEEN moment::date-2 AND moment::date+1
                    ORDER BY day,version DESC
                ) current_shift WHERE begins<=moment AND finishes>moment AND epoch=worker.site_epoch;
                SELECT * INTO duty FROM public.official_duties WHERE organisation_id=org AND member_id=worker.id
                    AND epoch=worker.site_epoch AND state='approved' AND begins<=moment AND finishes>moment;
                IF shift.kind='rest' OR (duty.id IS NULL AND shift.kind IS NULL)
                    OR EXISTS(SELECT FROM public.leave_requests WHERE organisation_id=org AND member_id=worker.id
                        AND state='approved' AND moment::date BETWEEN starts AND ends)
                    OR EXISTS(SELECT FROM public.partial_leave_requests WHERE organisation_id=org AND member_id=worker.id
                        AND state='approved' AND begins<=moment AND finishes>moment)
                    THEN RETURN NULL; END IF;
                mode:=CASE WHEN duty.id IS NOT NULL THEN 'duty' ELSE shift.kind END;
                zone_name:=coalesce(duty.zone,shift.zone);
                SELECT * INTO agreement FROM public.worker_agreements WHERE organisation_id=org
                    AND member_id=worker.id ORDER BY version DESC LIMIT 1;
                IF (moment AT TIME ZONE zone_name)::date<agreement.starts_on
                    OR (moment AT TIME ZONE zone_name)::date>agreement.ends_on
                    OR public.is_holiday(org,(moment AT TIME ZONE zone_name)::date)
                    OR (mode='remote' AND setup->>'arrangement' NOT IN ('remote','hybrid'))
                    THEN RETURN NULL; END IF;
                IF mode='onsite' THEN
                    IF setup->>'arrangement' NOT IN ('onsite','hybrid') OR NOT EXISTS(
                        SELECT FROM (SELECT * FROM public.site_access_events WHERE organisation_id=org
                            AND member_id=worker.id AND code=shift.site ORDER BY version DESC LIMIT 1) g
                        JOIN public.locations l ON l.organisation_id=org AND l.code=g.code AND l.active
                            AND l.version=g.site_version AND l.zone=shift.zone
                        WHERE g.version=shift.grant_version AND g.epoch=worker.site_epoch
                            AND g.until_date+1>=shift.finishes
                    ) THEN RETURN NULL; END IF;
                    SELECT coalesce((SELECT enabled FROM public.geofence_events WHERE organisation_id=org
                        AND code IS NULL ORDER BY version DESC LIMIT 1),false) INTO fence;
                    SELECT max(version) INTO fence_rev FROM public.geofence_events WHERE organisation_id=org;
                    IF fence AND expected IS NOT NULL AND public.clock_inside(org,shift.site,point) IS NOT TRUE
                        THEN RETURN NULL; END IF;
                END IF;
            END IF;
            plan:=jsonb_build_object('direction',direction_now,'version',rev,'kind',mode,
                'key_version',approval->'version','epoch',worker.site_epoch,'assignment',setup->'revision',
                'zone',zone_name,'shift_day',shift.day,'shift_version',shift.version,'duty',duty.id,
                'agreement',agreement.version,'fence',fence,'boundary_version',fence_rev);
            IF expected IS NOT NULL THEN
                IF expected<>plan OR deadline IS NULL OR deadline<=clock_timestamp()
                    OR fence<>(point IS NOT NULL) THEN RETURN NULL; END IF;
                INSERT INTO public.clock_events(organisation_id,member_id,version,direction,context,recorded_at)
                    VALUES(org,worker.id,rev+1,direction_now,plan,moment) RETURNING * INTO prior;
            END IF;
            RETURN jsonb_build_object('plan',plan,'last',prior.recorded_at,'recorded',prior.direction);
        END $$
    """)
    signature = "public.work_clock(uuid,uuid,jsonb,jsonb,timestamptz)"
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve clock history with a reviewed forward migration.")
