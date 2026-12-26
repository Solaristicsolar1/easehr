"""Restrict search sources before opening any policy text."""

from alembic import op

revision = "0046_policy_sources"
down_revision = "0045_policy_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.policy_sources(sid uuid, org uuid, asset uuid, probe boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE rows_json jsonb; stamp timestamptz;
        BEGIN
            PERFORM FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND NOT m.suspended AND m.terminated_at IS NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner'
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM FROM public.organisations WHERE id=org FOR SHARE;
            IF (SELECT policies AND policy_search FROM public.file_rules
                WHERE organisation_id=org ORDER BY version DESC LIMIT 1) IS NOT TRUE
                THEN RETURN NULL; END IF;
            IF probe THEN RETURN 'true'::jsonb; END IF;
            stamp:=clock_timestamp();
            -- Administrative history permission never expands the searchable set.
            SELECT jsonb_agg(jsonb_build_object(
                'policy_id',p.policy_id,'version',p.version,'file_id',p.file_id,
                'starts_on',p.starts_on,'expires_on',p.expires_on,
                'restored_from',p.restored_from,'audience',p.audience,
                'sealed',encode(p.sealed,'base64')) ORDER BY p.policy_id,p.version)
            INTO rows_json FROM public.policy_versions p
            WHERE p.organisation_id=org AND (asset IS NULL OR p.file_id=asset)
                AND public.policy_state(p,stamp)='approved'
                AND public.file_access(sid,org,'retrieve',NULL,NULL,NULL,NULL,NULL,NULL,
                    'policy',p.file_id,NULL) IS NOT NULL;
            RETURN jsonb_build_object('items',coalesce(rows_json,'[]'::jsonb));
        END $$
    """)
    fn = "public.policy_sources(uuid,uuid,uuid,boolean)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    op.execute("DROP FUNCTION public.policy_sources(uuid,uuid,uuid,boolean)")
