"""Check signup eligibility and expose only the current user's invitation indicator."""

from alembic import op

revision = "0063_account_welcome"
down_revision = "0062_recruitment_activity"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE OR REPLACE FUNCTION public.signup_allowed(address text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
        DECLARE canonical text := lower(address COLLATE "C");
        BEGIN
            IF NOT public.take_verification_slot(sha256(convert_to('signup:'||canonical,'UTF8')),1,interval '1 minute')
            THEN RETURN false; END IF;
            -- Serialize with completion of an existing signup before checking users.
            PERFORM 1 FROM public.signups WHERE email=canonical FOR UPDATE;
            RETURN NOT EXISTS (SELECT FROM public.users WHERE lower(email)=canonical COLLATE "C");
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.has_invitation(sid uuid) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (
                SELECT FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.invitations i ON i.email=lower(u.email)
                WHERE s.id=sid AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                  AND s.created_at > statement_timestamp()-interval '8 hours'
                  AND s.last_seen > statement_timestamp()-interval '15 minutes'
                  AND i.state='sent' AND i.expires_at > statement_timestamp()
            )
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.has_invitation(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.has_invitation(uuid) TO easehr_mfa")


def downgrade():
    op.execute("DROP FUNCTION public.has_invitation(uuid)")
    op.execute("""
        CREATE OR REPLACE FUNCTION public.signup_allowed(address text) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.take_verification_slot(sha256(convert_to('signup:'||address,'UTF8')),1,interval '1 minute')
        $$
    """)
