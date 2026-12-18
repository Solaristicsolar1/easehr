"""Isolate WebAuthn credentials and expire pending operations on account changes."""

from alembic import op

revision = "0009_passkeys"
down_revision = "0008_mfa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # This separate local service only accepts loopback traffic.
    op.execute("""
        CREATE FUNCTION public.allow_passkey_source() RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.take_verification_slot(sha256('local-passkeys'::bytea),60,interval '1 minute')
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.allow_passkey_source() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.allow_passkey_source() TO easehr_mfa")
    op.execute("""
        CREATE TABLE public.passkeys (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
            credential_id bytea NOT NULL CONSTRAINT uq_passkeys_credential_id UNIQUE CHECK(octet_length(credential_id) BETWEEN 1 AND 1023),
            public_key bytea NOT NULL CONSTRAINT uq_passkeys_public_key UNIQUE,
            counter bigint NOT NULL CHECK(counter BETWEEN 0 AND 4294967295),
            backup_eligible boolean NOT NULL,
            name varchar(48) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT statement_timestamp()
        )
    """)
    op.execute("CREATE INDEX ix_passkeys_user_id ON public.passkeys(user_id)")
    op.execute("""
        CREATE TABLE public.passkey_challenges (
            user_id uuid PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
            ticket_hash bytea NOT NULL CONSTRAINT uq_passkey_challenges_ticket_hash UNIQUE, challenge bytea NOT NULL, expires_at timestamptz NOT NULL,
            action varchar(16) NOT NULL, stage varchar(16) NOT NULL, target uuid,
            name varchar(48) NOT NULL, credential_id bytea, public_key bytea,
            counter bigint, backup_eligible boolean
        )
    """)
    op.execute("""
        REVOKE ALL ON public.passkeys, public.passkey_challenges
        FROM PUBLIC, easehr_mailer, easehr_runtime, easehr_mfa
    """)
    op.execute("ALTER TABLE public.passkeys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.passkey_challenges ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY manage_keys ON public.passkeys TO easehr_mfa USING (true)"
    )
    op.execute(
        "CREATE POLICY manage_challenges ON public.passkey_challenges TO easehr_mfa USING (true)"
    )
    op.execute(
        "GRANT SELECT,INSERT,DELETE,UPDATE(name,counter) ON public.passkeys TO easehr_mfa"
    )
    op.execute(
        "GRANT SELECT,INSERT,DELETE,UPDATE ON public.passkey_challenges TO easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.lock_passkey_user(uid uuid) RETURNS text
        LANGUAGE sql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT u.email::text FROM public.users u JOIN public.password_credentials p
            ON p.user_id=u.id WHERE u.id=uid AND u.disabled_at IS NULL
            AND u.email_verified_at IS NOT NULL FOR UPDATE OF u,p
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.lock_passkey_user(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.lock_passkey_user(uuid) TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.cancel_passkey_challenge() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE uid uuid;
        BEGIN
            IF TG_TABLE_NAME='users' THEN uid:=OLD.id; ELSE uid:=OLD.user_id; END IF;
            DELETE FROM public.passkey_challenges WHERE user_id=uid;
            RETURN NULL;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.cancel_passkey_challenge() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER clear_key_flow AFTER UPDATE OF email,disabled_at,email_verified_at
        ON public.users FOR EACH ROW EXECUTE FUNCTION public.cancel_passkey_challenge()
    """)
    op.execute("""
        CREATE TRIGGER clear_key_flow AFTER UPDATE OR DELETE ON public.password_credentials
        FOR EACH ROW EXECUTE FUNCTION public.cancel_passkey_challenge()
    """)
    op.execute("""
        CREATE TRIGGER clear_key_flow AFTER UPDATE OF active_id OR DELETE ON public.mfa_factors
        FOR EACH ROW EXECUTE FUNCTION public.cancel_passkey_challenge()
    """)


def downgrade() -> None:
    # Dropping enrolled keys would silently restore weaker verification.
    op.execute("LOCK TABLE public.passkeys IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM public.passkeys) THEN
                RAISE EXCEPTION 'Cannot downgrade with enrolled passkeys';
            END IF;
        END $$
    """)
    op.execute("DROP FUNCTION public.allow_passkey_source()")
    op.execute("DROP TRIGGER clear_key_flow ON public.mfa_factors")
    op.execute("DROP TRIGGER clear_key_flow ON public.password_credentials")
    op.execute("DROP TRIGGER clear_key_flow ON public.users")
    op.execute("DROP FUNCTION public.cancel_passkey_challenge()")
    op.execute("DROP FUNCTION public.lock_passkey_user(uuid)")
    op.execute("DROP TABLE public.passkey_challenges")
    op.execute("DROP TABLE public.passkeys")
