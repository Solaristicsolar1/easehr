"""Create global user identities."""

import sqlalchemy as sa
from alembic import op

revision = "0002_create_users"
down_revision = "0001_create_organisations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "email",
            sa.String(254, collation="C"),
            nullable=False,
        ),
        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "disabled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_users"),
        ),
        sa.CheckConstraint(
            "email ~ '^[!-~]+$' AND email ~ '^[^@]{1,64}@[a-z0-9.-]+$'",
            name=op.f("ck_users_email_format"),
        ),
    )

    op.create_index(
        "uq_users_email_lower",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )

    op.execute("REVOKE ALL ON public.users FROM PUBLIC, easehr_runtime")

    op.execute("ALTER TABLE public.users ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("users")
