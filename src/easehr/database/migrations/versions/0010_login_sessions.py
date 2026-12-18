"""Server-side login sessions with transactional invalidation."""

from alembic import op

revision = "0010_login_sessions"
down_revision = "0009_passkeys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.login_sessions (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
            token_hash bytea NOT NULL CONSTRAINT uq_login_sessions_token_hash UNIQUE
                CHECK (octet_length(token_hash)=32),
            method varchar(12) NOT NULL CHECK (method IN ('totp','passkey')),
            browser varchar(20) NOT NULL,
            created_at timestamptz NOT NULL,
            last_seen timestamptz NOT NULL CHECK (last_seen >= created_at)
        )
    """)
    op.execute(
        "CREATE INDEX ix_login_sessions_user_id ON public.login_sessions(user_id)"
    )
    op.execute(
        "REVOKE ALL ON public.login_sessions FROM PUBLIC, easehr_runtime, easehr_mailer, easehr_mfa"
    )
    op.execute("ALTER TABLE public.login_sessions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY session_access ON public.login_sessions TO easehr_mfa USING (true)"
    )
    op.execute(
        "GRANT SELECT,INSERT,DELETE,UPDATE(last_seen) ON public.login_sessions TO easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.login_account(address text)
        RETURNS TABLE(uid uuid, credential text)
        LANGUAGE plpgsql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
        DECLARE candidate uuid;
        BEGIN
            SELECT id INTO candidate FROM public.users
            WHERE lower(email)=lower(address COLLATE "C");
            IF FOUND THEN
                RETURN QUERY SELECT candidate, a.credential
                FROM public.lock_mfa_account(candidate) a
                WHERE lower(a.recipient COLLATE "C")=lower(address COLLATE "C");
            END IF;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.login_account(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.login_account(text) TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.revoke_account_sessions() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE uid uuid;
        BEGIN
            IF TG_TABLE_NAME='users' THEN uid:=OLD.id;
            ELSIF TG_OP='INSERT' THEN uid:=NEW.user_id;
            ELSE uid:=OLD.user_id;
            END IF;
            DELETE FROM public.login_sessions WHERE user_id=uid;
            DELETE FROM public.passkey_challenges WHERE user_id=uid AND action='login';
            RETURN NULL;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.revoke_account_sessions() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER revoke_sessions AFTER UPDATE ON public.users FOR EACH ROW
        WHEN (OLD.email IS DISTINCT FROM NEW.email
              OR OLD.email_verified_at IS DISTINCT FROM NEW.email_verified_at
              OR OLD.disabled_at IS DISTINCT FROM NEW.disabled_at)
        EXECUTE FUNCTION public.revoke_account_sessions()
    """)
    op.execute("""
        CREATE TRIGGER revoke_sessions AFTER UPDATE OR DELETE ON public.password_credentials
        FOR EACH ROW EXECUTE FUNCTION public.revoke_account_sessions()
    """)
    op.execute("""
        CREATE TRIGGER revoke_sessions AFTER UPDATE OF active_id,recovery_hashes OR DELETE
        ON public.mfa_factors FOR EACH ROW EXECUTE FUNCTION public.revoke_account_sessions()
    """)
    op.execute("""
        CREATE TRIGGER revoke_sessions AFTER INSERT OR DELETE ON public.passkeys
        FOR EACH ROW EXECUTE FUNCTION public.revoke_account_sessions()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER revoke_sessions ON public.users")
    op.execute("DROP TRIGGER revoke_sessions ON public.password_credentials")
    op.execute("DROP TRIGGER revoke_sessions ON public.mfa_factors")
    op.execute("DROP TRIGGER revoke_sessions ON public.passkeys")
    op.execute("DROP FUNCTION public.revoke_account_sessions()")
    op.execute("DROP FUNCTION public.login_account(text)")
    op.execute("DELETE FROM public.passkey_challenges WHERE action='login'")
    op.execute("DROP TABLE public.login_sessions")
