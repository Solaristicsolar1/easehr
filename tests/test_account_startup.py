"""The migration process must not be needed to populate the live ORM registry."""

import subprocess
import sys
from pathlib import Path


def test_standalone_signup_metadata():
    # Importing migrations in pytest can hide missing models in the server process.
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import scripts.serve_accounts
from easehr.database.base import Base
assert "users" in Base.metadata.tables
assert "mfa_factors" in Base.metadata.tables
assert Base.metadata.sorted_tables
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        timeout=30,
    )
