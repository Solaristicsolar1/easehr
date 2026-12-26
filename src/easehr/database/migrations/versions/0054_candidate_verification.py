"""Require a listing-specific email challenge and track private CV cleanup."""

from alembic import op

revision = "0054_candidate_verification"
down_revision = "0053_candidate_intake"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.candidate_codes(
            proof bytea PRIMARY KEY CHECK(octet_length(proof)=32),
            listing_id uuid NOT NULL REFERENCES public.careers_listings(listing_id) ON DELETE CASCADE,
            email_tag bytea NOT NULL CHECK(octet_length(email_tag)=32),
            expires_at timestamptz NOT NULL)
    """)
    op.execute("""
        CREATE TABLE public.candidate_objects(
            id uuid PRIMARY KEY, organisation_id uuid NOT NULL,
            digest bytea NOT NULL CHECK(octet_length(digest)=32),
            retry_at timestamptz NOT NULL)
    """)
    for table in ("candidate_codes", "candidate_objects"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON public.{table} FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
        )
    op.execute("""
        INSERT INTO public.candidate_objects
        SELECT a.id,v.organisation_id,substr(a.cv,5),a.submitted_at+interval '90 days'
        FROM public.candidate_applications a JOIN public.careers_listings l ON l.listing_id=a.listing_id
        JOIN public.vacancy_versions v ON v.receipt=l.receipt
        WHERE octet_length(a.cv)=36 AND substr(a.cv,1,4)='R2v1'::bytea
    """)
    op.execute("""
        CREATE FUNCTION public.issue_candidate_code(company uuid, listing uuid, tag bytea, fingerprint bytea, challenge bytea)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            DELETE FROM public.candidate_codes WHERE proof IN (SELECT proof FROM public.candidate_codes
                WHERE expires_at<=clock_timestamp() LIMIT 100 FOR UPDATE SKIP LOCKED);
            IF public.intake_gate(company,listing,tag,false) IS NULL
                OR NOT public.take_verification_slot(sha256('mail-listing:'::bytea||uuid_send(listing)),30,interval '1 minute')
                OR NOT public.take_verification_slot(sha256('mail-candidate:'::bytea||fingerprint),3,interval '15 minutes')
                THEN RETURN false; END IF;
            INSERT INTO public.candidate_codes VALUES(challenge,listing,fingerprint,clock_timestamp()+interval '15 minutes');
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.prepare_candidate(listing uuid,fingerprint bytea,challenge bytea,app_id uuid,org uuid,checksum bytea)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF NOT EXISTS(SELECT FROM public.candidate_codes WHERE proof=challenge AND listing_id=listing
                AND email_tag=fingerprint AND expires_at>clock_timestamp()) THEN RETURN false; END IF;
            IF checksum IS NOT NULL THEN
                INSERT INTO public.candidate_objects VALUES(app_id,org,checksum,clock_timestamp()+interval '1 hour');
            END IF;
            RETURN true;
        END $$
    """)
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.accept_candidate(uuid,uuid,bytea,uuid,bytea,bytea,boolean,bytea) FROM easehr_runtime"
    )
    op.execute("""
        CREATE FUNCTION public.submit_verified(company uuid,listing uuid,tag bytea,app_id uuid,
            fingerprint bytea,encrypted bytea,has_note boolean,document bytea,challenge bytea)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE result text;
        BEGIN
            DELETE FROM public.candidate_codes WHERE proof=challenge AND listing_id=listing
                AND email_tag=fingerprint AND expires_at>clock_timestamp();
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF octet_length(document)=36 AND substr(document,1,4)='R2v1'::bytea THEN
                UPDATE public.candidate_objects SET retry_at=clock_timestamp()+interval '90 days'
                    WHERE id=app_id AND digest=substr(document,5) AND retry_at>clock_timestamp();
                IF NOT FOUND THEN RETURN NULL; END IF;
            END IF;
            result:=public.accept_candidate(company,listing,tag,app_id,fingerprint,encrypted,has_note,document);
            IF result IS DISTINCT FROM 'accepted' THEN
                DELETE FROM public.candidate_objects WHERE id=app_id;
            END IF;
            RETURN result;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.expire_candidates()
        RETURNS TABLE(asset uuid, company uuid, checksum bytea)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            DELETE FROM public.candidate_codes WHERE proof IN (SELECT proof FROM public.candidate_codes
                WHERE expires_at<=clock_timestamp() LIMIT 500 FOR UPDATE SKIP LOCKED);
            WITH expired AS (
                DELETE FROM public.candidate_applications WHERE id IN (
                    SELECT id FROM public.candidate_applications WHERE submitted_at<=clock_timestamp()-interval '90 days'
                    LIMIT 100 FOR UPDATE SKIP LOCKED) RETURNING id
            )
            DELETE FROM public.file_scopes WHERE kind='cv' AND application_id=file_id AND file_id IN (SELECT id FROM expired);
            RETURN QUERY UPDATE public.candidate_objects o SET retry_at=clock_timestamp()+interval '1 hour'
                WHERE o.id IN (SELECT c.id FROM public.candidate_objects c WHERE c.retry_at<=clock_timestamp()
                    AND NOT EXISTS(SELECT FROM public.candidate_applications a WHERE a.id=c.id)
                    ORDER BY c.retry_at LIMIT 25 FOR UPDATE SKIP LOCKED)
                RETURNING o.id,o.organisation_id,o.digest;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.finish_candidate_cleanup(asset uuid,checksum bytea)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            DELETE FROM public.candidate_objects o WHERE o.id=asset AND o.digest=checksum
                AND NOT EXISTS(SELECT FROM public.candidate_applications a WHERE a.id=asset)
        $$
    """)
    for fn in (
        "issue_candidate_code(uuid,uuid,bytea,bytea,bytea)",
        "prepare_candidate(uuid,bytea,bytea,uuid,uuid,bytea)",
        "submit_verified(uuid,uuid,bytea,uuid,bytea,bytea,boolean,bytea,bytea)",
        "expire_candidates()",
        "finish_candidate_cleanup(uuid,bytea)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_runtime")


def downgrade():
    raise RuntimeError("Preserve email verification and pending CV cleanup.")
