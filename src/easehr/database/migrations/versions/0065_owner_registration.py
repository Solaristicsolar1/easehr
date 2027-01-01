"""Allow fresh MFA for registration only. Preserve privileged operation checks."""

from alembic import op

revision = "0065_owner_registration"
down_revision = "0064_join_policy"
branch_labels = None
depends_on = None

OLD = "ELSIF NOT strong THEN RETURN NULL;"
NEW = """ELSIF NOT strong AND NOT EXISTS (
                SELECT FROM public.login_sessions AS recent
                WHERE recent.id=sid AND recent.user_id=person
                  AND recent.method IN ('totp','passkey')
                  AND action_name IN ('register','verify')
            ) THEN RETURN NULL;"""


def change_gate(before: str, after: str) -> None:
    # Preserve the migrator-owned function's ACL, search path and other checks.
    op.execute(f"""
        DO $migration$
        DECLARE
            definition text := pg_catalog.pg_get_functiondef(
                'public.onboard_core(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea)'::regprocedure
            );
        BEGIN
            IF cardinality(string_to_array(definition,$old${before}$old$)) <> 2
                OR strpos(definition,$fresh$s.created_at>stamp-interval '5 minutes'$fresh$)=0 THEN
                RAISE EXCEPTION 'Unexpected onboarding function. Review the registration gate.';
            END IF;
            EXECUTE replace(definition,$old${before}$old$,$new${after}$new$);
        END $migration$;
    """)


def upgrade() -> None:
    change_gate(OLD, NEW)


def downgrade() -> None:
    change_gate(NEW, OLD)
