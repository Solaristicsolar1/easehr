"""Coordinate interview changes and queue encrypted local notifications."""

from alembic import op

revision = "0059_interview_followup"
down_revision = "0058_interview_schedule"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE public.interview_schedules
            DROP CONSTRAINT interview_schedules_state_check,
            ADD CONSTRAINT interview_state CHECK(state IN ('waiting','declined','proposed','confirmed','cancelled')),
            ADD COLUMN generation integer NOT NULL DEFAULT 0
    """)
    op.execute("""
        CREATE TABLE public.interview_notices(
            application_id uuid NOT NULL REFERENCES public.interview_schedules(application_id) ON DELETE CASCADE,
            generation integer NOT NULL, kind text NOT NULL CHECK(kind IN ('confirmation','reminder','alternatives','cancellation')),
            due_at timestamptz NOT NULL, envelope bytea CHECK(octet_length(envelope) BETWEEN 29 AND 2048),
            outcome text NOT NULL DEFAULT 'queued' CHECK(outcome IN ('queued','accepted','failed','unknown','obsolete')),
            attempts integer NOT NULL DEFAULT 0, claim uuid, updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(application_id,generation,kind))
    """)
    op.execute("ALTER TABLE public.interview_notices ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.interview_notices FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute(
        "ALTER FUNCTION public.schedule_info(uuid,integer) RENAME TO base_schedule_info"
    )
    op.execute("""
        CREATE FUNCTION public.schedule_info(app_id uuid,rev integer)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.base_schedule_info(app_id,rev) || jsonb_build_object(
                'generation',s.generation,
                'overdue',s.state='waiting' AND s.expires_at<=now()+interval '5 days')
            FROM public.interview_schedules s WHERE s.application_id=app_id AND s.review_version=rev
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.hr_schedule(app_id uuid,rev integer)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.schedule_info(app_id,rev) || jsonb_build_object('notices',coalesce((
                SELECT jsonb_agg(jsonb_build_object('kind',n.kind,'outcome',n.outcome,'due',n.due_at)
                    ORDER BY n.due_at) FROM public.interview_notices n JOIN public.interview_schedules s
                    ON s.application_id=n.application_id AND s.generation=n.generation
                WHERE n.application_id=app_id),'[]'::jsonb))
        $$
    """)
    for fn in ("schedule_info", "hr_schedule"):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn}(uuid,integer) FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
    op.execute("""
        CREATE OR REPLACE FUNCTION public.latest_candidate_review(app_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT r || jsonb_build_object('deliveries',public.interview_attempts(app_id),
                'schedule',public.hr_schedule(app_id,(r->>'version')::integer))
            FROM public.candidate_review_snapshot(app_id) r
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.interview_contact(sid uuid,org uuid,listing uuid,app_id uuid)
        RETURNS bytea LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF public.review_candidates(sid,org,listing,NULL,NULL) IS NULL THEN RETURN NULL; END IF;
            RETURN (SELECT details FROM public.candidate_applications WHERE id=app_id AND listing_id=listing
                AND submitted_at>clock_timestamp()-interval '90 days');
        END $$
    """)
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.book_interview(uuid,uuid,uuid,uuid,integer,timestamptz) FROM easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.coordinate_interview(sid uuid,org uuid,listing uuid,app_id uuid,rev integer,
            expected integer,operation text,chosen timestamptz,digest bytea,contact bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE current_slot public.interview_schedules%ROWTYPE; answer jsonb; event text;
            reminder timestamptz; stamp timestamptz;
        BEGIN
            IF contact IS NULL OR (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope')
                IS DISTINCT FROM 'hr' THEN RETURN NULL; END IF;
            SELECT i.* INTO current_slot FROM public.interview_schedules i
                JOIN public.candidate_applications a ON a.id=i.application_id
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=org
                JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=org
                JOIN public.login_sessions s ON s.id=sid AND s.user_id=m.user_id
                WHERE a.id=app_id AND a.listing_id=listing AND v.status='approved'
                AND i.generation=expected AND i.review_version=rev AND i.reviewer_id=m.id
                AND a.submitted_at>clock_timestamp()-interval '90 days'
                AND m.user_id=v.author AND m.role='hr' AND m.site_epoch=l.reviewer_epoch
                AND NOT m.suspended AND m.terminated_at IS NULL AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                FOR UPDATE OF a,i FOR SHARE OF m,v;
            IF NOT FOUND OR EXISTS(SELECT FROM public.candidate_reviews WHERE application_id=app_id AND version>rev)
                OR current_slot.state IN ('declined','cancelled') OR current_slot.starts_at<=clock_timestamp()
                THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            IF operation='book' THEN
                answer:=public.book_interview(sid,org,listing,app_id,rev,chosen);
                IF answer IS NULL OR answer ? 'conflict' THEN RETURN answer; END IF;
                event:='confirmation';
                reminder:=CASE WHEN chosen>stamp+interval '24 hours' THEN chosen-interval '24 hours'
                    WHEN chosen>stamp+interval '1 hour' THEN chosen-interval '1 hour' END;
                UPDATE public.interview_schedules SET generation=expected+1 WHERE application_id=app_id;
            ELSIF operation IN ('alternatives','cancel') THEN
                event:=CASE WHEN operation='cancel' THEN 'cancellation' ELSE 'alternatives' END;
                IF operation='alternatives' AND (digest IS NULL OR
                   (current_slot.state='waiting' AND current_slot.expires_at>stamp+interval '5 days'))
                    THEN RETURN NULL; END IF;
                UPDATE public.interview_schedules SET generation=expected+1,
                    state=CASE WHEN operation='cancel' THEN 'cancelled' ELSE 'waiting' END,
                    proof=CASE WHEN operation='cancel' THEN proof ELSE digest END,
                    expires_at=stamp+interval '7 days',first_slot=NULL,second_slot=NULL,zone=NULL,
                    replied_at=NULL,starts_at=NULL,confirmed_at=NULL WHERE application_id=app_id;
            ELSE RETURN NULL; END IF;
            UPDATE public.interview_notices SET outcome='obsolete',envelope=NULL,updated_at=stamp
                WHERE application_id=app_id AND outcome='queued';
            INSERT INTO public.interview_notices(application_id,generation,kind,due_at,envelope)
                VALUES(app_id,expected+1,event,stamp,contact);
            IF reminder IS NOT NULL THEN
                INSERT INTO public.interview_notices(application_id,generation,kind,due_at,envelope)
                    VALUES(app_id,expected+1,'reminder',reminder,contact);
            END IF;
            RETURN jsonb_build_object('schedule',public.hr_schedule(app_id,rev));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.next_interview_notice(key_tag bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE job record; ticket uuid:=gen_random_uuid();
        BEGIN
            SELECT n.*,i.starts_at,i.zone,l.listing_id,v.organisation_id,
                (i.generation=n.generation AND v.status='approved' AND l.reviewer_id=i.reviewer_id
                AND m.site_epoch=l.reviewer_epoch AND m.role='hr' AND m.user_id=v.author
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND a.submitted_at>clock_timestamp()-interval '90 days'
                AND NOT EXISTS(SELECT FROM public.candidate_reviews WHERE application_id=a.id AND version>i.review_version)
                AND CASE WHEN n.kind='alternatives' THEN i.state='waiting' AND i.expires_at>clock_timestamp()
                    WHEN n.kind='cancellation' THEN i.state='cancelled'
                    ELSE i.state='confirmed' AND i.starts_at>clock_timestamp() END) AS active
                INTO job FROM public.interview_notices n
                JOIN public.interview_schedules i ON i.application_id=n.application_id
                JOIN public.candidate_applications a ON a.id=i.application_id
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt
                JOIN public.memberships m ON m.id=i.reviewer_id AND m.organisation_id=v.organisation_id
                JOIN public.users u ON u.id=m.user_id
                WHERE n.outcome='queued' AND n.due_at<=clock_timestamp() AND l.intake_tag=key_tag
                ORDER BY n.due_at LIMIT 1 FOR UPDATE OF n SKIP LOCKED;
            IF NOT FOUND THEN RETURN NULL; END IF;
            UPDATE public.interview_notices SET outcome=CASE WHEN job.active THEN 'unknown' ELSE 'obsolete' END,
                claim=ticket,attempts=attempts+1,updated_at=clock_timestamp(),
                envelope=CASE WHEN job.active THEN envelope END
                WHERE application_id=job.application_id AND generation=job.generation AND kind=job.kind;
            IF job.active IS NOT TRUE THEN RETURN '{}'::jsonb; END IF;
            RETURN jsonb_build_object('claim',ticket,'app',job.application_id,'generation',job.generation,
                'org',job.organisation_id,'listing',job.listing_id,'kind',job.kind,
                'contact',encode(job.envelope,'base64'),'starts',job.starts_at,'zone',job.zone);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.finish_interview_notice(ticket uuid,result text)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            UPDATE public.interview_notices SET updated_at=clock_timestamp(),claim=NULL,
                outcome=CASE WHEN result='failed' AND attempts<3 THEN 'queued' ELSE result END,
                due_at=CASE WHEN result='failed' AND attempts<3 THEN clock_timestamp()+interval '1 minute' ELSE due_at END,
                envelope=CASE WHEN result='failed' AND attempts<3 THEN envelope END
            WHERE claim=ticket AND outcome='unknown' AND result IN ('accepted','failed','unknown')
        $$
    """)
    for fn in (
        "interview_contact(uuid,uuid,uuid,uuid)",
        "coordinate_interview(uuid,uuid,uuid,uuid,integer,integer,text,timestamptz,bytea,bytea)",
        "next_interview_notice(bytea)",
        "finish_interview_notice(uuid,text)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_mfa")


def downgrade():
    raise RuntimeError("Preserve interview changes and notification history.")
