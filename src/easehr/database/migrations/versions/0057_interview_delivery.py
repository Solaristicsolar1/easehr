"""Commit an exclusive Mailpit attempt before contacting SMTP."""

from alembic import op

revision = "0057_interview_delivery"
down_revision = "0056_interview_review"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.interview_deliveries(
            application_id uuid NOT NULL,
            attempt integer NOT NULL CHECK(attempt BETWEEN 1 AND 3),
            review_version integer NOT NULL,
            reviewer_id uuid NOT NULL,
            claim_id uuid NOT NULL DEFAULT gen_random_uuid() CONSTRAINT uq_interview_deliveries_claim_id UNIQUE,
            outcome text NOT NULL DEFAULT 'unknown' CHECK(outcome IN ('unknown','accepted','failed')),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            finished_at timestamptz,
            PRIMARY KEY(application_id,attempt),
            FOREIGN KEY(application_id,review_version)
                REFERENCES public.candidate_reviews(application_id,version) ON DELETE CASCADE)
    """)
    op.execute("ALTER TABLE public.interview_deliveries ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.interview_deliveries FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.interview_attempts(app_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT coalesce(jsonb_agg(jsonb_build_object(
                'attempt',attempt,'version',review_version,'outcome',outcome,
                'started_at',started_at,'finished_at',finished_at) ORDER BY attempt DESC),'[]'::jsonb)
            FROM public.interview_deliveries WHERE application_id=app_id
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.interview_attempts(uuid) FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute(
        "ALTER FUNCTION public.latest_candidate_review(uuid) RENAME TO candidate_review_snapshot"
    )
    op.execute("""
        CREATE FUNCTION public.latest_candidate_review(app_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.candidate_review_snapshot(app_id) ||
                jsonb_build_object('deliveries',public.interview_attempts(app_id))
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.latest_candidate_review(uuid) FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.claim_interview(sid uuid,org uuid,listing uuid,app_id uuid,
            expected integer,number integer,receipt bytea,key_tag bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE actor uuid; contact bytea; approved public.candidate_reviews%ROWTYPE;
            prior public.interview_deliveries%ROWTYPE; token uuid;
        BEGIN
            IF (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope')
                IS DISTINCT FROM 'hr' THEN RETURN NULL; END IF;
            SELECT m.id,a.details INTO actor,contact FROM public.candidate_applications a
                JOIN public.careers_listings l ON l.listing_id=a.listing_id
                JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=org
                JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=org
                JOIN public.login_sessions s ON s.id=sid AND s.user_id=m.user_id
                WHERE a.id=app_id AND a.listing_id=listing AND l.intake_tag=key_tag
                AND a.submitted_at>clock_timestamp()-interval '90 days' AND v.status='approved'
                AND m.user_id=v.author AND m.role='hr' AND m.site_epoch=l.reviewer_epoch
                AND NOT m.suspended AND m.terminated_at IS NULL AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                FOR UPDATE OF a FOR SHARE OF m,v;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO approved FROM public.candidate_reviews WHERE application_id=app_id
                ORDER BY version DESC LIMIT 1;
            IF approved.stage IS DISTINCT FROM 'approved' OR approved.version IS DISTINCT FROM expected
                OR approved.reviewer_id IS DISTINCT FROM actor OR receipt IS DISTINCT FROM sha256(approved.sealed)
                THEN RETURN NULL; END IF;
            SELECT * INTO prior FROM public.interview_deliveries WHERE application_id=app_id
                ORDER BY attempt DESC LIMIT 1;
            IF number IS DISTINCT FROM coalesce(prior.attempt,0)+1 OR number>3
                OR coalesce(prior.outcome,'failed')<>'failed' THEN RETURN NULL; END IF;
            INSERT INTO public.interview_deliveries(application_id,attempt,review_version,reviewer_id)
                VALUES(app_id,number,expected,actor) RETURNING claim_id INTO token;
            RETURN jsonb_build_object('claim',token,'details',encode(contact,'base64'),
                'sealed',encode(approved.sealed,'base64'),'stage','approved','version',expected);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.finish_interview(token uuid,result text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE app_id uuid;
        BEGIN
            UPDATE public.interview_deliveries SET outcome=result,finished_at=clock_timestamp()
                WHERE claim_id=token AND finished_at IS NULL AND result IN ('failed','accepted','unknown')
                RETURNING application_id INTO app_id;
            IF NOT FOUND THEN RETURN NULL; END IF;
            RETURN jsonb_build_object('deliveries',public.interview_attempts(app_id));
        END $$
    """)
    for fn in (
        "claim_interview(uuid,uuid,uuid,uuid,integer,integer,bytea,bytea)",
        "finish_interview(uuid,text)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_mfa")


def downgrade():
    raise RuntimeError("Preserve delivery records and duplicate protection.")
