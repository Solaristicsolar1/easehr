"""Pair a permitted CV with its own published requirements."""

from alembic import op

revision = "0055_cv_evidence"
down_revision = "0054_candidate_verification"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION public.cv_evidence(sid uuid,org uuid,listing uuid,app_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE permitted jsonb;
        BEGIN
            IF app_id IS NULL THEN RETURN NULL; END IF;
            permitted:=public.review_candidates(sid,org,listing,app_id,NULL);
            IF permitted->>'cv' IS NULL THEN RETURN NULL; END IF;
            RETURN (SELECT permitted || jsonb_build_object('requirements',l.posting->'requirements')
                FROM public.careers_listings l WHERE l.listing_id=listing);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.cv_evidence(uuid,uuid,uuid,uuid) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.cv_evidence(uuid,uuid,uuid,uuid) TO easehr_mfa"
    )


def downgrade():
    op.execute("DROP FUNCTION public.cv_evidence(uuid,uuid,uuid,uuid)")
