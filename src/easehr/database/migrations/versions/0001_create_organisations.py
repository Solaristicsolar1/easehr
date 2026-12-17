"""Create the organisations table."""

import sqlalchemy as sa
from alembic import op

revision = "0001_create_organisations"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the organisations table and restrict access."""

    op.create_table(
        "organisations",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "name",
            sa.String(255),
            nullable=False,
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
            name=op.f("pk_organisations"),
        ),
        sa.CheckConstraint(
            "name ~ '[^[:space:]]'",
            name=op.f("ck_organisations_name_not_blank"),
        ),
    )

    op.execute("REVOKE ALL ON public.organisations FROM PUBLIC, easehr_runtime")

    op.execute("ALTER TABLE public.organisations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Remove the organisations table."""

    op.drop_table("organisations")
