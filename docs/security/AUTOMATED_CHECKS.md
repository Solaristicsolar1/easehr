# Phase 5.3B.3C — Automatic checks

The [workflow](../../.github/workflows/checks.yml) starts two jobs together
on GitHub pushes and pull requests that include this workflow.

1. **Python and integration tests** checks the locked packages, style and
   common unsafe Python patterns. It runs the tests with temporary PostgreSQL
   and Mailpit services, then asks OSV about known problems in the package
   versions. The advisory check needs network access and uses the experimental
   audit command in the pinned version of uv.
2. **Scan commit history** uses Gitleaks to look for keys and passwords
   in commits reachable from the checked revision. It hides matching values.
   Removing a key from the latest file does not erase an earlier commit.

The jobs have read-only repository access and no deployment credentials.
Review edits to the workflow and its pinned tools carefully. A green result
cannot prove that permissions are correct or that every secret was found.
GitHub only blocks merging if the repository rules require the checks.

## When a check fails

Open the failed step in Actions. For a real exposed key, revoke it first
and follow the [incident guidance](SECURITY_POLICY.md). For an advisory,
review the affected version, update the lockfile and repeat the tests.
An unavailable advisory service means the scan is incomplete.

Run the Python checks locally from the project folder with Python 3.12,
uv 0.13.9 and Docker Compose available. The WebAuthn tests also need Chrome or Chromium. Run `uv run playwright install chromium` if neither is installed.

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check src tests scripts
uv run ruff check --select S src scripts
bash scripts/db_roles.sh test
uv audit --locked
```

For the history scan, set GITHUB_WORKSPACE to the full path of the checkout
and run the Docker command in the workflow. Use a full clone.
