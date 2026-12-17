from sqlalchemy import Column, Index, Integer, MetaData, Table, UniqueConstraint

from easehr.database.base import Base


def test_tenant_constraint_names():
    """Verify that composite database objects receive distinct names."""

    metadata = MetaData(
        naming_convention=Base.metadata.naming_convention,
    )

    table = Table(
        "employees",
        metadata,
        Column("tenant_id", Integer),
        Column("staff_no", Integer),
        Column("user_id", Integer),
        UniqueConstraint("tenant_id", "staff_no"),
        UniqueConstraint("tenant_id", "user_id"),
    )

    names = {
        item.name for item in table.constraints if isinstance(item, UniqueConstraint)
    }

    assert names == {
        "uq_employees_tenant_id_staff_no",
        "uq_employees_tenant_id_user_id",
    }

    index = Index(
        None,
        table.c.tenant_id,
        table.c.user_id,
    )

    assert index.name == "ix_employees_tenant_id_user_id"
