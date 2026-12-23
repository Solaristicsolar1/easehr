"""Human-approved exceptions to an employee's normal work location."""

from alembic import op

revision = "0032_official_duties"
down_revision = "0031_recurring_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.official_duties(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),organisation_id uuid NOT NULL,member_id uuid NOT NULL,
            epoch uuid NOT NULL,kind text NOT NULL CHECK(kind IN ('training','errand','business_trip','temporary_assignment')),
            arrangement text NOT NULL CHECK(arrangement IN ('offsite','remote')),
            evidence text NOT NULL CHECK(evidence IN ('manager','register','certificate')),
            begins timestamptz NOT NULL, finishes timestamptz NOT NULL, zone text NOT NULL,
            requester uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            state text NOT NULL CHECK(state IN ('pending','approved','rejected','withdrawn','cancelled')),
            decided_by uuid,decided_at timestamptz,cancelled_by uuid,cancelled_at timestamptz,
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            CHECK(finishes>begins AND finishes-begins<=interval '744 hours'),
            CHECK((state='pending')=(decided_by IS NULL)),CHECK((decided_at IS NULL)=(decided_by IS NULL)),
            CHECK(state NOT IN ('approved','rejected','cancelled') OR decided_by<>requester),
            CHECK((state='cancelled')=(cancelled_by IS NOT NULL)),CHECK((cancelled_at IS NULL)=(cancelled_by IS NULL)))
    """)
    op.execute(
        "CREATE INDEX duty_employee ON public.official_duties(organisation_id,member_id,begins)"
    )
    op.execute("ALTER TABLE public.official_duties ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.official_duties FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.duty_conflict(org uuid,target uuid,b timestamptz,f timestamptz,tz text)
        RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS(SELECT FROM public.leave_requests r WHERE r.organisation_id=org AND r.member_id=target
                AND r.state='approved' AND r.starts::timestamp AT TIME ZONE 'UTC'<f
                AND (r.ends+1)::timestamp AT TIME ZONE 'UTC'>b)
            OR EXISTS(SELECT FROM (
                SELECT DISTINCT ON(day) kind,begins,finishes FROM public.schedule_events
                WHERE organisation_id=org AND member_id=target AND day BETWEEN
                    (b AT TIME ZONE 'UTC')::date-2 AND (f AT TIME ZONE 'UTC')::date+2 ORDER BY day,version DESC
            ) s WHERE s.kind='rest' AND s.begins<f AND s.finishes>b)
            OR EXISTS(SELECT FROM generate_series(0,((f-interval '1 microsecond') AT TIME ZONE tz)::date
                -(b AT TIME ZONE tz)::date) i WHERE public.is_holiday(org,(b AT TIME ZONE tz)::date+i)
            )
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.duty_conflict(uuid,uuid,timestamptz,timestamptz,text) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.official_duty(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; subject public.memberships%ROWTYPE;
            target uuid:=(input->>'member_id')::uuid; item public.official_duties%ROWTYPE;
            b timestamptz:=(input->>'begins')::timestamptz; f timestamptz:=(input->>'finishes')::timestamptz;
            tz text:=input->>'zone'; result jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','propose','approve','reject','withdraw','cancel') THEN RETURN NULL; END IF;
            IF step<>'list' THEN PERFORM FROM public.organisations WHERE id=org FOR UPDATE; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id WHERE s.id=sid AND m.organisation_id=org
                AND s.created_at>clock_timestamp()-interval '5 minutes' AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND (m.role='employee' OR (m.role IN ('hr','manager') AND s.bound_pair)) FOR SHARE OF m,u;
            IF NOT FOUND OR NOT EXISTS(SELECT FROM public.memberships o JOIN public.users u ON u.id=o.user_id
                WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended AND o.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL) THEN RETURN NULL; END IF;
            IF target IS NULL AND viewer.role='employee' THEN target:=viewer.id; END IF;
            SELECT m.* INTO subject FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.id=target AND m.role='employee' AND NOT m.suspended
                AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND (viewer.role='hr' OR m.id=viewer.id OR (viewer.role='manager' AND m.manager_id=viewer.id))
                FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step='propose' THEN
                IF viewer.role='hr' OR b<clock_timestamp()-interval '7 days' OR b>=f
                    OR f-b>interval '744 hours' OR public.duty_conflict(org,target,b,f,tz)
                    OR (SELECT count(*) FROM public.official_duties d WHERE d.organisation_id=org
                        AND d.member_id=target AND d.epoch=subject.site_epoch
                        AND (d.state='pending' OR (d.state='approved' AND d.finishes>statement_timestamp())))>=100
                    OR EXISTS(SELECT FROM public.official_duties d WHERE d.organisation_id=org
                        AND d.member_id=target AND d.epoch=subject.site_epoch AND d.state IN ('approved','pending')
                        AND d.begins<f AND d.finishes>b) THEN RETURN NULL; END IF;
                INSERT INTO public.official_duties(organisation_id,member_id,epoch,kind,arrangement,evidence,
                    begins,finishes,zone,requester,state)
                    VALUES(org,target,subject.site_epoch,input->>'kind',input->>'arrangement',input->>'evidence',
                        b,f,tz,viewer.user_id,'pending');
            ELSIF step<>'list' THEN
                SELECT * INTO item FROM public.official_duties WHERE organisation_id=org AND member_id=target
                    AND id=(input->>'ticket')::uuid AND epoch=subject.site_epoch FOR UPDATE;
                IF NOT FOUND THEN RETURN NULL; END IF;
                IF step='cancel' THEN
                    IF viewer.role<>'hr' OR item.state<>'approved' OR item.begins<=clock_timestamp() THEN RETURN NULL; END IF;
                    UPDATE public.official_duties SET state='cancelled',cancelled_by=viewer.user_id,
                        cancelled_at=clock_timestamp() WHERE id=item.id;
                ELSE
                    IF item.state<>'pending' THEN RETURN NULL; END IF;
                    IF step='withdraw' THEN
                        IF item.requester<>viewer.user_id THEN RETURN NULL; END IF;
                    ELSIF viewer.role<>'hr' OR item.requester=viewer.user_id OR subject.user_id=viewer.user_id
                        THEN RETURN NULL;
                    END IF;
                    IF step='approve' AND (public.duty_conflict(org,target,item.begins,item.finishes,item.zone)
                        OR NOT EXISTS(SELECT FROM public.memberships r JOIN public.users u ON u.id=r.user_id
                            WHERE r.organisation_id=org AND r.user_id=item.requester AND NOT r.suspended
                            AND r.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                            AND (r.id=target OR (r.role='manager' AND r.id=subject.manager_id)))) THEN RETURN NULL; END IF;
                    UPDATE public.official_duties SET state=CASE step WHEN 'approve' THEN 'approved'
                        WHEN 'reject' THEN 'rejected' ELSE 'withdrawn' END,
                        decided_by=viewer.user_id,decided_at=clock_timestamp() WHERE id=item.id;
                END IF;
            END IF;
            SELECT coalesce(jsonb_agg(jsonb_build_object('ticket',d.id,'kind',d.kind,'arrangement',d.arrangement,
                'evidence',d.evidence,'zone',d.zone,'state',d.state,'mine',viewer.user_id=d.requester,
                'source',CASE WHEN d.requester=subject.user_id THEN 'Employee' ELSE 'Manager' END,
                'start',to_char(d.begins AT TIME ZONE d.zone,'YYYY-MM-DD HH24:MI'),
                'end',to_char(d.finishes AT TIME ZONE d.zone,'YYYY-MM-DD HH24:MI'),
                'started',d.begins<=clock_timestamp(),'retrospective',d.begins<d.created_at,
                'review',d.state IN ('pending','approved') AND public.duty_conflict(org,target,d.begins,d.finishes,d.zone))
                ORDER BY (d.state='pending') DESC,d.created_at DESC),'[]'::jsonb)
                INTO result FROM (SELECT * FROM public.official_duties WHERE organisation_id=org AND member_id=target
                    AND epoch=subject.site_epoch ORDER BY (state='pending') DESC,
                    (state='approved' AND finishes>statement_timestamp()) DESC,created_at DESC LIMIT 100) d;
            RETURN jsonb_build_object('items',result);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.official_duty(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.official_duty(uuid,uuid,text,jsonb) TO easehr_mfa"
    )
    op.execute(
        "ALTER FUNCTION public.work_schedule(uuid,uuid,text,jsonb) RENAME TO base_schedule"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.base_schedule(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_mfa,easehr_mailer,easehr_runtime"
    )
    op.execute("""
        CREATE FUNCTION public.work_schedule(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            result jsonb; target uuid:=(input->>'member_id')::uuid; days jsonb;
        BEGIN
            -- Resolve only a subject already authorised by the original schedule function.
            result:=public.base_schedule(sid,org,step,input);
            IF result IS NULL OR NOT (result ? 'days') THEN RETURN result; END IF;
            IF target IS NULL THEN
                SELECT m.id INTO target FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                    WHERE s.id=sid AND m.organisation_id=org AND m.role='employee';
            END IF;
            SELECT coalesce(jsonb_agg(entry||CASE WHEN blocks IS NULL THEN '{}'::jsonb
                ELSE jsonb_build_object('duties',blocks) END ORDER BY entry->>'day'),'[]'::jsonb)
                INTO days FROM jsonb_array_elements(result->'days') entry
                LEFT JOIN LATERAL (
                    SELECT jsonb_agg(jsonb_build_object('kind',d.kind,'arrangement',d.arrangement,
                        'start',to_char(greatest(d.begins,p.begins) AT TIME ZONE p.zone,'YYYY-MM-DD HH24:MI'),
                        'end',to_char(least(d.finishes,p.finishes) AT TIME ZONE p.zone,'YYYY-MM-DD HH24:MI'),
                        'review',(entry->>'review')::boolean OR public.duty_conflict(org,target,d.begins,d.finishes,d.zone))
                        ORDER BY d.begins) AS blocks
                    FROM public.schedule_events p JOIN public.memberships m ON m.organisation_id=org AND m.id=target
                    JOIN public.official_duties d ON d.organisation_id=org AND d.member_id=target AND d.epoch=m.site_epoch
                        AND d.state='approved' AND d.begins<p.finishes AND d.finishes>p.begins
                    WHERE p.organisation_id=org AND p.member_id=target AND p.day=(entry->>'day')::date
                        AND p.version=(entry->>'version')::integer
                ) covered ON true;
            RETURN jsonb_set(result,'{days}',days);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve duty decisions with a reviewed forward migration.")
