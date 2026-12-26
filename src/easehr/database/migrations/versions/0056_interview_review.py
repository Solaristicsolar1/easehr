"""Append-only private review history, removed with the parent application."""

from alembic import op

revision = "0056_interview_review"
down_revision = "0055_cv_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.candidate_reviews(
            application_id uuid NOT NULL REFERENCES public.candidate_applications(id) ON DELETE CASCADE,
            version integer NOT NULL CHECK(version>0),
            reviewer_id uuid NOT NULL,
            stage text NOT NULL CHECK(stage IN ('reviewed','hold','draft','approved')),
            sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 29 AND 12000),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(application_id,version))
    """)
    op.execute("ALTER TABLE public.candidate_reviews ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.candidate_reviews FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.latest_candidate_review(app_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('version',r.version,'stage',r.stage,'sealed',encode(r.sealed,'base64'),
                'history',(SELECT jsonb_agg(to_jsonb(h) ORDER BY h.version DESC) FROM (
                    SELECT version,stage,recorded_at FROM public.candidate_reviews
                    WHERE application_id=app_id ORDER BY version DESC LIMIT 10) h))
            FROM public.candidate_reviews r WHERE r.application_id=app_id ORDER BY r.version DESC LIMIT 1
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.latest_candidate_review(uuid) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.review_inbox(sid uuid,org uuid,listing uuid,cursor_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE page jsonb;
        BEGIN
            page:=public.review_candidates(sid,org,listing,NULL,cursor_id);
            IF page IS NULL THEN RETURN NULL; END IF;
            RETURN jsonb_set(page,'{items}',COALESCE((
                SELECT jsonb_agg(item||jsonb_build_object('review',public.latest_candidate_review((item->>'id')::uuid))
                    ORDER BY pos) FROM jsonb_array_elements(page->'items') WITH ORDINALITY AS t(item,pos)
            ),'[]'::jsonb));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.record_candidate_review(sid uuid,org uuid,listing uuid,app_id uuid,
            expected integer,target text,payload bytea,key_tag bytea,receipt bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE actor uuid; previous public.candidate_reviews%ROWTYPE;
        BEGIN
            IF (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope') IS DISTINCT FROM 'hr'
                OR target IS NULL OR target NOT IN ('reviewed','hold','draft','approved')
                THEN RETURN NULL; END IF;
            SELECT m.id INTO actor FROM public.candidate_applications a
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
            SELECT * INTO previous FROM public.candidate_reviews
                WHERE application_id=app_id ORDER BY version DESC LIMIT 1;
            IF expected IS DISTINCT FROM coalesce(previous.version,0) THEN RETURN NULL; END IF;
            IF target='approved' THEN
                IF previous.stage IS DISTINCT FROM 'draft' OR payload IS NOT NULL
                    OR receipt IS DISTINCT FROM sha256(previous.sealed) THEN RETURN NULL; END IF;
                payload:=previous.sealed;
            ELSIF payload IS NULL OR (target='draft' AND coalesce(previous.stage,'new') NOT IN ('reviewed','draft'))
                THEN RETURN NULL;
            END IF;
            INSERT INTO public.candidate_reviews(application_id,version,reviewer_id,stage,sealed)
                VALUES(app_id,expected+1,actor,target,payload);
            RETURN public.latest_candidate_review(app_id);
        END $$
    """)
    for fn in (
        "review_inbox(uuid,uuid,uuid,uuid)",
        "record_candidate_review(uuid,uuid,uuid,uuid,integer,text,bytea,bytea,bytea)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_mfa")


def downgrade():
    raise RuntimeError("Preserve candidate review history.")
