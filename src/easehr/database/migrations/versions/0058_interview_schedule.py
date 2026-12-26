"""Local interview replies and reviewer-scoped 30 minute bookings."""

from alembic import op

revision = "0058_interview_schedule"
down_revision = "0057_interview_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.interview_schedules(
            application_id uuid PRIMARY KEY REFERENCES public.candidate_applications(id) ON DELETE CASCADE,
            proof bytea NOT NULL CONSTRAINT uq_interview_schedules_proof UNIQUE CHECK(octet_length(proof)=32),
            review_version integer NOT NULL, reviewer_id uuid NOT NULL,
            expires_at timestamptz NOT NULL,
            state text NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting','declined','proposed','confirmed')),
            zone text, first_slot timestamptz, second_slot timestamptz, replied_at timestamptz,
            starts_at timestamptz, confirmed_at timestamptz,
            CHECK((state='confirmed')=(starts_at IS NOT NULL)),
            CHECK(starts_at IS NULL OR starts_at IN (first_slot,second_slot)))
    """)
    op.execute("ALTER TABLE public.interview_schedules ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.interview_schedules FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.complete_invitation(token uuid,result text,digest bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE output jsonb;
        BEGIN
            output:=public.finish_interview(token,result);
            IF output IS NOT NULL AND result='accepted' THEN
                INSERT INTO public.interview_schedules(application_id,proof,review_version,reviewer_id,expires_at)
                SELECT application_id,digest,review_version,reviewer_id,finished_at+interval '7 days'
                FROM public.interview_deliveries WHERE claim_id=token;
            END IF;
            RETURN output;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.finish_interview(uuid,text) FROM easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.schedule_info(app_id uuid,rev integer)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('state',CASE WHEN state='waiting' AND expires_at<=now() THEN 'expired' ELSE state END,
                'first',first_slot,'second',second_slot,'zone',zone,'starts_at',starts_at,
                'replied_at',replied_at,'confirmed_at',confirmed_at)
            FROM public.interview_schedules WHERE application_id=app_id AND review_version=rev
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.schedule_info(uuid,integer) FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION public.latest_candidate_review(app_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT r || jsonb_build_object('deliveries',public.interview_attempts(app_id),
                'schedule',public.schedule_info(app_id,(r->>'version')::integer))
            FROM public.candidate_review_snapshot(app_id) r
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.reply_interview(digest bytea,choice text,tz text,slot1 timestamptz,slot2 timestamptz)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE reservation public.interview_schedules%ROWTYPE; deadline timestamptz;
        BEGIN
            IF NOT public.take_verification_slot(sha256('local-interview-reply'::bytea),60,interval '1 minute')
                THEN RETURN NULL; END IF;
            SELECT i.* INTO reservation FROM public.interview_schedules i
                JOIN public.candidate_applications a ON a.id=i.application_id
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt
                JOIN public.memberships m ON m.id=i.reviewer_id AND m.organisation_id=v.organisation_id
                JOIN public.users u ON u.id=m.user_id
                WHERE i.proof=digest AND v.status='approved' AND l.reviewer_id=m.id AND m.site_epoch=l.reviewer_epoch
                AND m.role='hr' AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND a.submitted_at>clock_timestamp()-interval '90 days'
                FOR SHARE OF a,v,m,u FOR UPDATE OF i;
            IF NOT FOUND OR EXISTS(SELECT FROM public.candidate_reviews WHERE application_id=reservation.application_id
                AND version>reservation.review_version) THEN RETURN NULL; END IF;
            IF choice='status' THEN
                RETURN public.schedule_info(reservation.application_id,reservation.review_version);
            END IF;
            IF reservation.state<>'waiting' OR reservation.expires_at<=clock_timestamp()
                THEN RETURN NULL; END IF;
            IF choice='accept' THEN
                SELECT least(clock_timestamp()+interval '30 days',submitted_at+interval '90 days'-interval '30 minutes')
                    INTO deadline FROM public.candidate_applications WHERE id=reservation.application_id;
                IF slot1 IS NULL OR slot2 IS NULL OR tz IS NULL OR length(tz)>80
                    OR least(slot1,slot2)<=clock_timestamp()+interval '15 minutes'
                    OR greatest(slot1,slot2)>deadline OR abs(extract(epoch FROM slot1-slot2))<1800
                    THEN RETURN NULL; END IF;
                UPDATE public.interview_schedules SET state='proposed',zone=tz,first_slot=slot1,
                    second_slot=slot2,replied_at=clock_timestamp() WHERE proof=digest;
            ELSIF choice='decline' THEN
                UPDATE public.interview_schedules SET state='declined',replied_at=clock_timestamp() WHERE proof=digest;
            ELSE RETURN NULL; END IF;
            RETURN public.schedule_info(reservation.application_id,reservation.review_version);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.book_interview(sid uuid,org uuid,listing uuid,app_id uuid,rev integer,chosen timestamptz)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE actor uuid;
        BEGIN
            IF (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope')
                IS DISTINCT FROM 'hr' THEN RETURN NULL; END IF;
            SELECT m.id INTO actor FROM public.candidate_applications a
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=org
                JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=org
                JOIN public.login_sessions s ON s.id=sid AND s.user_id=m.user_id
                WHERE a.id=app_id AND a.listing_id=listing AND v.status='approved'
                AND a.submitted_at>clock_timestamp()-interval '90 days'
                AND m.user_id=v.author AND m.role='hr' AND m.site_epoch=l.reviewer_epoch
                AND NOT m.suspended AND m.terminated_at IS NULL AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                FOR UPDATE OF a FOR SHARE OF m,v;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended('interview:'||actor::text,0));
            IF NOT EXISTS(SELECT FROM public.interview_schedules WHERE application_id=app_id
                AND review_version=rev AND reviewer_id=actor AND state='proposed' AND chosen IN (first_slot,second_slot))
                OR EXISTS(SELECT FROM public.candidate_reviews WHERE application_id=app_id AND version>rev)
                THEN RETURN NULL; END IF;
            IF chosen<=clock_timestamp() OR EXISTS(
                SELECT FROM public.interview_schedules i
                JOIN public.candidate_applications a ON a.id=i.application_id
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt
                WHERE i.reviewer_id=actor AND v.organisation_id=org AND v.status='approved'
                AND i.starts_at>chosen-interval '30 minutes' AND i.starts_at<chosen+interval '30 minutes'
                AND NOT EXISTS(SELECT FROM public.candidate_reviews r WHERE r.application_id=i.application_id
                    AND r.version>i.review_version))
                THEN RETURN jsonb_build_object('conflict',true); END IF;
            UPDATE public.interview_schedules SET state='confirmed',starts_at=chosen,confirmed_at=clock_timestamp()
                WHERE application_id=app_id;
            RETURN jsonb_build_object('schedule',public.schedule_info(app_id,rev));
        END $$
    """)
    for fn, role in (
        ("complete_invitation(uuid,text,bytea)", "easehr_mfa"),
        ("reply_interview(bytea,text,text,timestamptz,timestamptz)", "easehr_runtime"),
        ("book_interview(uuid,uuid,uuid,uuid,integer,timestamptz)", "easehr_mfa"),
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO {role}")


def downgrade():
    raise RuntimeError("Preserve interview responses and confirmed times.")
