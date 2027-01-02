"""Authenticator MFA for company actions and a permanent creator limit."""

from alembic import op
from sqlalchemy import text

revision = "0068_authenticator"
down_revision = "0067_owner_workspace"
branch_labels = None
depends_on = None

# Replace only the factor predicate. Preserve role, company, freshness, locks,
# search path, grants and independent approvals in each named function.
GATES = {
    "company_access": ("s.bound_pair FROM", "(s.method='totp') AS bound_pair FROM"),
    **dict.fromkeys(
        [
            "onboard",
            "onboard_core",
            "workforce",
            "attendance_setup",
            "location_groups",
            "site_access",
            "geofence_setup",
            "manage_locations",
            "base_schedule",
            "schedule_day",
            "official_duty",
            "team_calendar",
            "security_review",
            "private_case",
        ],
        ("s.bound_pair", "(s.method='totp')"),
    ),
    **dict.fromkeys(
        ["first_reviewer", "worker_agreement", "documents", "whole_leave"],
        ("bound_pair", "(method='totp')"),
    ),
    **dict.fromkeys(
        [
            "file_access",
            "company_policies",
            "policy_sources",
            "agent_activity",
            "vacancy_review",
            "publish_vacancy",
            "review_candidates",
            "record_candidate_review",
            "claim_interview",
            "book_interview",
            "coordinate_interview",
            "recruitment_summary",
            "recruitment_activity",
        ],
        ("s.method='passkey' AND s.bound_pair", "(s.method='totp')"),
    ),
    **dict.fromkeys(
        ["vacancy_draft_gate", "ownership_step"],
        ("s.bound_pair AND s.method='passkey'", "(s.method='totp')"),
    ),
    "owner_workspace": ("s.method IN ('totp','passkey')", "(s.method='totp')"),
}
CHECK = "IF action_name='register' THEN"
LIMIT = """IF action_name IN ('register','verify') AND NOT public.can_found(sid)
                THEN RETURN NULL; END IF;
            IF action_name='register' THEN"""
CHANGES = [
    # Preview access never grants submission, publication or access to applicant records.
    (
        "vacancy_draft_gate",
        "m.role='hr' AND NOT m.suspended",
        "m.role IN ('hr','root_owner') AND NOT m.suspended",
    ),
    (
        "work_clock",
        """approval:=public.attendance_key(sid,org,'view',NULL,NULL,NULL);
            IF approval IS NULL OR approval->>'state'<>'approved' OR approval->>'current_key'<>'true'""",
        """IF NOT EXISTS(SELECT FROM public.login_sessions s WHERE s.id=sid AND s.method='totp'
                     AND s.created_at>clock_timestamp()-interval '5 minutes')""",
    ),
    ("work_clock", "'key_version',approval->'version'", "'authentication','totp'"),
    (
        "clock_history",
        "IF public.attendance_key(sid,org,'view',NULL,NULL,NULL) IS NULL",
        """IF NOT EXISTS(SELECT FROM public.login_sessions s JOIN public.memberships m ON m.user_id=s.user_id
        WHERE s.id=sid AND s.method='totp' AND m.organisation_id=org AND m.role='employee'
        AND NOT m.suspended AND m.terminated_at IS NULL AND s.last_seen>clock_timestamp()-interval '15 minutes'
        AND s.created_at>clock_timestamp()-interval '8 hours')""",
    ),
    *((name, *pair) for name, pair in GATES.items()),
    ("onboard_core", "recent.method IN ('totp','passkey')", "recent.method='totp'"),
    ("onboard_core", CHECK, LIMIT),
    (
        "onboard",
        "IF action_name='join-policy' THEN",
        "IF action_name='join-policy' THEN RETURN NULL;",
    ),
]


def patch(name, before, after):
    # Preserve the existing grants and fail closed if a function has drifted.
    db = op.get_bind()
    definition = db.execute(
        text("""
        SELECT pg_catalog.pg_get_functiondef(p.oid)
        FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='public' AND p.proname=:name AND strpos(p.prosrc,:before)>0
          AND p.proowner=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)
        """),
        {"name": name, "before": before},
    ).scalar_one()
    if definition.count(before) != 1:
        raise RuntimeError(f"Unexpected gate for {name}")
    db.exec_driver_sql(definition.replace(before, after))


def upgrade():
    # Existing cookies must never gain authority during the upgrade.
    op.execute("DELETE FROM public.login_sessions")
    op.execute("DELETE FROM public.passkey_challenges")
    op.execute("""CREATE FUNCTION public.can_found(sid uuid) RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        SELECT EXISTS(SELECT FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
          WHERE s.id=sid AND u.email_verified_at IS NOT NULL AND u.disabled_at IS NULL
          AND NOT EXISTS(SELECT FROM public.company_events e WHERE e.actor=u.id
                         AND e.action='company_created' AND e.allowed)
          AND NOT EXISTS(SELECT FROM public.memberships m WHERE m.user_id=u.id AND m.role='root_owner'))
        $$""")
    op.execute("REVOKE ALL ON FUNCTION public.can_found(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.can_found(uuid) TO easehr_mfa")
    # onboard_core holds FOR UPDATE OF u through registration and verification.
    for change in CHANGES:
        patch(*change)


def downgrade():
    op.execute("DELETE FROM public.login_sessions")
    for name, before, after in reversed(CHANGES):
        patch(name, after, before)
    op.execute("DROP FUNCTION public.can_found(uuid)")
