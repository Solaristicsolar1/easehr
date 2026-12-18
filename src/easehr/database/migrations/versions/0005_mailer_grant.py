"""Allow the mail worker to issue verification tokens."""

from alembic import op

revision = "0005_mailer_grant"
down_revision = "0004_email_verifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        GRANT EXECUTE
        ON FUNCTION public.issue_email_verification(uuid, bytea)
        TO easehr_mailer
    """)


def downgrade() -> None:
    op.execute("""
        REVOKE EXECUTE
        ON FUNCTION public.issue_email_verification(uuid, bytea)
        FROM easehr_mailer
    """)
