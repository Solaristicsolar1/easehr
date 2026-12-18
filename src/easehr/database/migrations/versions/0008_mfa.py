"""Isolate MFA state, audit records and account-bound attempt limits."""

from alembic import op

revision = "0008_mfa"
down_revision = "0007_verification_api"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.mfa_factors (
            user_id uuid PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
            active_id uuid, encrypted_seed bytea, last_step bigint,
            recovery_hashes bytea[] NOT NULL,
            pending_id uuid, pending_seed bytea, expires_at timestamptz,
            CHECK (num_nonnulls(active_id,encrypted_seed,last_step) IN (0,3)),
            CHECK (num_nonnulls(pending_id,pending_seed,expires_at) IN (0,3)),
            CHECK (cardinality(recovery_hashes) <= 10)
        )
    """)
    op.execute("""
        CREATE TABLE public.mfa_events (
            id uuid PRIMARY KEY, user_id uuid NOT NULL, action varchar(32) NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT statement_timestamp()
        )
    """)
    op.execute("""
        REVOKE ALL ON public.mfa_factors, public.mfa_events
        FROM PUBLIC, easehr_runtime, easehr_mailer, easehr_mfa
    """)
    op.execute("ALTER TABLE public.mfa_factors ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.mfa_events ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE ON public.mfa_factors TO easehr_mfa")
    op.execute(
        "CREATE POLICY factor_access ON public.mfa_factors TO easehr_mfa USING (true)"
    )
    op.execute("GRANT INSERT ON public.mfa_events TO easehr_mfa")
    op.execute(
        "CREATE POLICY event_append ON public.mfa_events FOR INSERT TO easehr_mfa WITH CHECK (true)"
    )
    op.execute("""
        CREATE FUNCTION public.lock_mfa_account(uid uuid)
        RETURNS TABLE (credential text, recipient text, eligible boolean)
        LANGUAGE plpgsql SECURITY DEFINER STRICT SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT public.take_verification_slot(
                sha256('mfa:'::bytea || uuid_send(uid)), 5, interval '5 minutes'
            ) THEN RETURN; END IF;
            RETURN QUERY SELECT p.password_hash::text, u.email::text,
                p.password_changed_at >= u.email_verified_at
            FROM public.users u JOIN public.password_credentials p ON p.user_id=u.id
            WHERE u.id=uid AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
            FOR UPDATE OF u,p;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.lock_mfa_account(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.lock_mfa_account(uuid) TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.clear_pending_mfa() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            uid uuid;
        BEGIN
            IF TG_TABLE_NAME='users' THEN uid := OLD.id;
            ELSE uid := OLD.user_id;
            END IF;
            UPDATE public.mfa_factors SET pending_id=NULL,pending_seed=NULL,expires_at=NULL
            WHERE user_id=uid;
            RETURN NEW;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.clear_pending_mfa() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER clear_pending_mfa AFTER UPDATE ON public.users FOR EACH ROW
        WHEN (OLD.email IS DISTINCT FROM NEW.email OR OLD.disabled_at IS DISTINCT FROM NEW.disabled_at
            OR OLD.email_verified_at IS DISTINCT FROM NEW.email_verified_at)
        EXECUTE FUNCTION public.clear_pending_mfa()
    """)

    op.execute("""
        CREATE TRIGGER cancel_mfa_on_credential_change AFTER UPDATE OR DELETE
        ON public.password_credentials FOR EACH ROW
        EXECUTE FUNCTION public.clear_pending_mfa()
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER cancel_mfa_on_credential_change ON public.password_credentials"
    )
    op.execute("DROP TRIGGER clear_pending_mfa ON public.users")
    op.execute("DROP FUNCTION public.clear_pending_mfa()")
    op.execute("DROP FUNCTION public.lock_mfa_account(uuid)")
    op.execute("DROP TABLE public.mfa_events")
    op.execute("DROP TABLE public.mfa_factors")
