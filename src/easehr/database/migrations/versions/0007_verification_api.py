"""Shared verification limits and narrow email-to-outbox lookup."""

from alembic import op

revision = "0007_verification_api"
down_revision = "0006_verification_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.verification_limits (
            bucket bytea CONSTRAINT pk_verification_limits PRIMARY KEY,
            hits integer NOT NULL,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE INDEX ix_verification_limits_expires_at
        ON public.verification_limits(expires_at)
    """)
    op.execute("""
        REVOKE ALL ON public.verification_limits FROM PUBLIC, easehr_runtime, easehr_mailer
    """)
    op.execute("ALTER TABLE public.verification_limits ENABLE ROW LEVEL SECURITY")
    op.execute("""
        CREATE FUNCTION public.take_verification_slot(bucket_id bytea, quota integer,
                                                      period interval)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            stamp timestamptz := statement_timestamp();
        BEGIN
            DELETE FROM public.verification_limits WHERE bucket IN (
                SELECT bucket FROM public.verification_limits
                WHERE expires_at <= stamp ORDER BY expires_at
                LIMIT 16 FOR UPDATE SKIP LOCKED
            );
            INSERT INTO public.verification_limits AS v VALUES (bucket_id,1,stamp+period)
            ON CONFLICT (bucket) DO UPDATE SET
                hits = CASE WHEN v.expires_at <= stamp THEN 1 ELSE v.hits+1 END,
                expires_at = CASE WHEN v.expires_at <= stamp THEN stamp+period
                                  ELSE v.expires_at END
            WHERE v.expires_at <= stamp OR v.hits < quota;
            RETURN FOUND;
        END
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.take_verification_slot(bytea,integer,interval) FROM PUBLIC"
    )
    op.execute("""
        CREATE FUNCTION public.allow_verification_source(source_key bytea, confirming boolean)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT public.take_verification_slot(
                sha256(CASE WHEN confirming THEN 'confirm'::bytea ELSE 'request'::bytea END
                       || source_key),
                20, interval '1 minute')
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.allow_verification_source(bytea,boolean) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.allow_verification_source(bytea,boolean) TO easehr_runtime"
    )
    op.execute("""
        CREATE FUNCTION public.request_email_verification(address text)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            uid uuid;
            canonical text := lower(address COLLATE "C");
        BEGIN
            IF NOT public.take_verification_slot(
                sha256(convert_to('address:' || canonical, 'UTF8')), 5, interval '1 hour'
            ) THEN RETURN; END IF;

            SELECT id INTO uid FROM public.users
            WHERE lower(email) = canonical COLLATE "C" FOR UPDATE;
            IF FOUND THEN
                PERFORM public.enqueue_verification(uid);
            END IF;
        END
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.request_email_verification(text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.request_email_verification(text) TO easehr_runtime"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION public.request_email_verification(text)")
    op.execute("DROP FUNCTION public.allow_verification_source(bytea,boolean)")
    op.execute("DROP FUNCTION public.take_verification_slot(bytea,integer,interval)")
    op.execute("DROP TABLE public.verification_limits")
