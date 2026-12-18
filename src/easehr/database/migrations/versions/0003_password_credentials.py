"""Store one optional password credential per user."""

import sqlalchemy as sa
from alembic import op

revision = "0003_password_credentials"
down_revision = "0002_create_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "password_credentials",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id"),
            primary_key=True,
        ),
        sa.Column(
            "password_hash",
            sa.String(256),
            nullable=False,
        ),
        *(
            sa.Column(
                name,
                sa.DateTime(timezone=True),
                server_default=sa.text("statement_timestamp()"),
                nullable=False,
            )
            for name in (
                "password_changed_at",
                "created_at",
                "updated_at",
            )
        ),
        sa.CheckConstraint(
            "password_hash ~ '^[$]argon2id[$]v=19[$]m=[0-9]+,t=[0-9]+,p=[0-9]+"
            "[$][A-Za-z0-9+/]{22}[$][A-Za-z0-9+/]{43}$'",
            name=op.f("ck_password_credentials_argon2id_format"),
        ),
    )

    op.execute("REVOKE ALL ON public.password_credentials FROM PUBLIC, easehr_runtime")

    op.execute("ALTER TABLE public.password_credentials ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("password_credentials")
