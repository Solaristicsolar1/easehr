"""Quarantine lost authenticators until a new one is proved."""

from alembic import op

revision = "0011_lost_phone"
down_revision = "0010_login_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.mfa_factors
        ADD COLUMN phone_blocked boolean NOT NULL DEFAULT false
    """)
    op.execute("""
        CREATE TRIGGER block_old_key_setup AFTER UPDATE OF phone_blocked
        ON public.mfa_factors FOR EACH ROW WHEN (NEW.phone_blocked)
        EXECUTE FUNCTION public.cancel_passkey_challenge()
    """)
    # Activation issues ten codes. Fewer means recovery started without
    # a subsequent successful activation. Invalidate any old QR as well.
    op.execute("""
        UPDATE public.mfa_factors SET phone_blocked=true,
            pending_id=NULL, pending_seed=NULL, expires_at=NULL,
            recovery_hashes=recovery_hashes
        WHERE active_id IS NOT NULL AND cardinality(recovery_hashes)<10
    """)


def downgrade() -> None:
    op.execute("LOCK TABLE public.mfa_factors IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM public.mfa_factors WHERE phone_blocked) THEN
                RAISE EXCEPTION 'Cannot restore a blocked authenticator';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER block_old_key_setup ON public.mfa_factors")
    op.execute("ALTER TABLE public.mfa_factors DROP COLUMN phone_blocked")
