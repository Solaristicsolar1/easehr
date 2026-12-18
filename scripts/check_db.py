import asyncio

from sqlalchemy import text

from easehr.core.config import MailerSettings, MigrationSettings, Settings
from easehr.database.session import create_database_engine


async def check(
    settings: Settings,
    expected: str,
    can_create: bool,
) -> None:
    engine = create_database_engine(settings.database_url)

    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text("""
                    SELECT
                        current_user,
                        rolsuper,
                        rolbypassrls,
                        rolcreatedb,
                        rolcreaterole,
                        has_schema_privilege(
                            'public',
                            'CREATE'
                        )
                    FROM pg_roles
                    WHERE rolname = current_user
                """)
            )

            expected_result = (
                expected,
                False,
                False,
                False,
                False,
                can_create,
            )

            if result.one() != expected_result:
                raise SystemExit(f"Unexpected privileges for {expected}")

            print(expected, "OK")

    finally:
        await engine.dispose()


async def main() -> None:
    await check(
        Settings(),
        "easehr_runtime",
        False,
    )

    await check(
        MigrationSettings(),
        "easehr_migrator",
        True,
    )

    await check(
        MailerSettings(),
        "easehr_mailer",
        False,
    )


if __name__ == "__main__":
    asyncio.run(main())
