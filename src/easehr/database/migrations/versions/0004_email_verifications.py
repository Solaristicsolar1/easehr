"""Add single-use email verification."""

from alembic import op

revision = "0004_email_verifications"
down_revision = "0003_password_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.email_verifications (
            user_id uuid CONSTRAINT pk_email_verifications PRIMARY KEY
                CONSTRAINT fk_email_verifications_user_id_users
                REFERENCES public.users(id) ON DELETE CASCADE,

            token_hash bytea NOT NULL
                CONSTRAINT uq_email_verifications_token_hash UNIQUE,

            issued_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,

            CONSTRAINT ck_email_verifications_digest_size
                CHECK (octet_length(token_hash) = 32),

            CONSTRAINT ck_email_verifications_expiry
                CHECK (expires_at > issued_at)
        )
    """)

    op.execute("REVOKE ALL ON public.email_verifications FROM PUBLIC, easehr_runtime")

    op.execute("ALTER TABLE public.email_verifications ENABLE ROW LEVEL SECURITY")

    op.execute("""
        CREATE FUNCTION public.invalidate_email_verification()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
        BEGIN
            IF NEW.email IS DISTINCT FROM OLD.email THEN
                NEW.email_verified_at := NULL;
            END IF;

            DELETE FROM public.email_verifications
            WHERE user_id = OLD.id;

            RETURN NEW;
        END;
        $$
    """)

    op.execute(
        "REVOKE ALL ON FUNCTION public.invalidate_email_verification() FROM PUBLIC"
    )

    op.execute("""
        CREATE TRIGGER reset_email_verification
        BEFORE UPDATE OF email, disabled_at ON public.users
        FOR EACH ROW
        WHEN (
            OLD.email IS DISTINCT FROM NEW.email OR
            OLD.disabled_at IS DISTINCT FROM NEW.disabled_at
        )
        EXECUTE FUNCTION public.invalidate_email_verification()
    """)

    op.execute("""
        CREATE FUNCTION public.issue_email_verification(
            uid uuid,
            digest bytea
        )
        RETURNS text
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
        DECLARE
            recipient text;
            issued timestamptz;
        BEGIN
            SELECT email
            INTO recipient
            FROM public.users
            WHERE id = uid
              AND disabled_at IS NULL
              AND email_verified_at IS NULL
            FOR UPDATE;

            IF NOT FOUND THEN
                RETURN NULL;
            END IF;

            issued := clock_timestamp();

            INSERT INTO public.email_verifications AS v (
                user_id,
                token_hash,
                issued_at,
                expires_at
            )
            VALUES (
                uid,
                digest,
                issued,
                issued + interval '30 minutes'
            )
            ON CONFLICT (user_id)
            DO UPDATE SET
                token_hash = excluded.token_hash,
                issued_at = excluded.issued_at,
                expires_at = excluded.expires_at
            WHERE v.issued_at <= issued - interval '60 seconds';

            IF NOT FOUND THEN
                RETURN NULL;
            END IF;

            RETURN recipient;
        END;
        $$
    """)

    op.execute("""
        REVOKE ALL
        ON FUNCTION public.issue_email_verification(uuid, bytea)
        FROM PUBLIC, easehr_runtime
    """)

    op.execute("""
        CREATE FUNCTION public.consume_email_verification(
            proof bytea
        )
        RETURNS boolean
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
        DECLARE
            uid uuid;
            digest bytea;
        BEGIN
            IF proof IS NULL OR octet_length(proof) <> 64 THEN
                RETURN false;
            END IF;

            digest := sha256(proof);

            SELECT user_id
            INTO uid
            FROM public.email_verifications
            WHERE token_hash = digest;

            IF NOT FOUND THEN
                RETURN false;
            END IF;

            PERFORM 1
            FROM public.users
            WHERE id = uid
              AND disabled_at IS NULL
              AND email_verified_at IS NULL
            FOR UPDATE;

            IF NOT FOUND THEN
                RETURN false;
            END IF;

            DELETE FROM public.email_verifications
            WHERE user_id = uid
              AND token_hash = digest
              AND expires_at > clock_timestamp();

            IF NOT FOUND THEN
                RETURN false;
            END IF;

            UPDATE public.users
            SET email_verified_at = clock_timestamp(),
                updated_at = clock_timestamp()
            WHERE id = uid;

            RETURN true;
        END;
        $$
    """)

    op.execute(
        "REVOKE ALL ON FUNCTION public.consume_email_verification(bytea) FROM PUBLIC"
    )

    op.execute("""
        GRANT EXECUTE
        ON FUNCTION public.consume_email_verification(bytea)
        TO easehr_runtime
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION public.consume_email_verification(bytea)")

    op.execute("DROP FUNCTION public.issue_email_verification(uuid, bytea)")

    op.execute("DROP TRIGGER reset_email_verification ON public.users")

    op.execute("DROP FUNCTION public.invalidate_email_verification()")

    op.drop_table(
        "email_verifications",
        schema="public",
    )
