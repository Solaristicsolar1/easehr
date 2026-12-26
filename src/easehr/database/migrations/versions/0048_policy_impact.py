"""Review the audience of a pending policy without listing employee identities."""

from alembic import op

revision = "0048_policy_impact"
down_revision = "0047_policy_answers"
branch_labels = None
depends_on = None
FUNCTION = "public.policy_impact(uuid,uuid,uuid,integer,uuid)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.policy_impact(sid uuid, org uuid, series uuid, rev integer, asset uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE history jsonb; draft jsonb; current_row jsonb; totals jsonb;
        BEGIN
            -- Reuse the locked, manager-only history path. Never accept audience filters
            -- from the caller as that would allow arbitrary workforce queries.
            history:=public.company_policies(sid,org,'history',series,NULL,NULL,NULL,NULL,NULL,NULL,'{}',NULL);
            SELECT entry INTO draft FROM jsonb_array_elements(history->'items') entry
                WHERE entry->>'status'='pending' AND entry->>'file_id'=asset::text
                AND (entry->>'version')::integer=rev;
            IF draft IS NULL THEN RETURN NULL; END IF;
            SELECT entry INTO current_row FROM jsonb_array_elements(history->'items') entry
                WHERE entry->>'status'='approved';
            WITH readers AS MATERIALIZED (
                SELECT public.policy_facts(org,m.id) AS facts
                FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='employee' AND NOT m.suspended
                  AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
            ), coverage AS (
                SELECT (facts @> ((current_row->'audience')-'topic')) IS TRUE AS covered,
                       (facts @> ((draft->'audience')-'topic')) IS TRUE AS proposed
                FROM readers
            )
            SELECT jsonb_build_object(
                'joining', count(*) FILTER (WHERE proposed AND NOT covered),
                'staying', count(*) FILTER (WHERE proposed AND covered),
                'leaving', count(*) FILTER (WHERE NOT proposed AND covered)
            ) INTO totals FROM coverage;
            RETURN jsonb_build_object('counts',totals,
                'local_search',(SELECT policy_search FROM public.file_rules
                    WHERE organisation_id=org ORDER BY version DESC LIMIT 1),
                'items',CASE WHEN current_row IS NULL
                THEN jsonb_build_array(draft) ELSE jsonb_build_array(draft,current_row) END);
        END $$
    """)
    op.execute(
        f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO easehr_mfa")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {FUNCTION}")
