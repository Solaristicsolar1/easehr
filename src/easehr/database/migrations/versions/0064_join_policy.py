"""Allow an owner to strengthen the MFA check for employee invitations."""

from alembic import op

revision = "0064_join_policy"
down_revision = "0063_account_welcome"
branch_labels = None
depends_on = None

ARGS = "(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea)"


def upgrade():
    op.execute(
        "ALTER TABLE public.organisations ADD COLUMN require_join_keys boolean NOT NULL DEFAULT false"
    )
    op.execute("""
        CREATE FUNCTION public.invited_email(address text) RETURNS boolean
        LANGUAGE sql STRICT SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS(SELECT FROM public.invitations WHERE email=lower(address COLLATE "C")
                AND state='sent' AND expires_at>clock_timestamp())
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.invited_email(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.invited_email(text) TO easehr_mfa")
    op.execute(f"ALTER FUNCTION public.onboard{ARGS} RENAME TO onboard_core")
    op.execute(
        f"REVOKE ALL ON FUNCTION public.onboard_core{ARGS} FROM PUBLIC,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.onboard(sid uuid, action_name text, org uuid, item uuid,
            label text, dept text, job text, address text, requested_role text,
            manager uuid, proof bytea) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            output jsonb; required boolean; strong boolean; actor uuid;
        BEGIN
            IF action_name IN ('preview','accept') THEN
                -- Lock the same company row as the policy writer for the whole operation.
                SELECT o.require_join_keys,s.bound_pair INTO required,strong
                FROM public.login_sessions s JOIN public.users u ON s.user_id=u.id
                JOIN public.invitations i ON i.email=lower(u.email)
                JOIN public.organisations o ON o.id=i.organisation_id
                WHERE s.id=sid AND i.fingerprint=proof AND i.state='sent'
                  AND i.expires_at>clock_timestamp() FOR UPDATE OF o;
                IF NOT FOUND OR (required AND NOT strong) THEN RETURN NULL; END IF;
            END IF;
            IF action_name='join-policy' THEN
                -- The core list operation validates fresh bound-pair proof, membership
                -- and company ownership, and holds the organisation lock.
                output := public.onboard_core(sid,'list',org,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
                IF output->>'role' IS DISTINCT FROM 'root_owner' OR label IS NULL
                   OR label NOT IN ('required','standard') THEN RETURN NULL; END IF;
                SELECT user_id INTO STRICT actor FROM public.login_sessions WHERE id=sid;
                UPDATE public.organisations SET require_join_keys=(label='required') WHERE id=org;
                INSERT INTO public.company_events(actor,organisation_id,action,allowed)
                  VALUES(actor,org,CASE WHEN label='required' THEN 'join_keys_on' ELSE 'join_keys_off' END,true);
                RETURN jsonb_build_object('required',label='required');
            END IF;
            output := public.onboard_core(sid,action_name,org,item,label,dept,job,address,requested_role,manager,proof);
            IF action_name='list' AND output IS NOT NULL THEN
                SELECT require_join_keys INTO required FROM public.organisations WHERE id=org;
                output := output || jsonb_build_object('require_join_keys',required);
            END IF;
            RETURN output;
        END $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION public.onboard{ARGS} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.onboard{ARGS} TO easehr_mfa")


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS(SELECT FROM public.organisations WHERE require_join_keys) THEN
                RAISE EXCEPTION 'An owner must disable the employee passkey requirement before downgrade';
            END IF;
        END $$
    """)
    op.execute(f"DROP FUNCTION public.onboard{ARGS}")
    op.execute(f"ALTER FUNCTION public.onboard_core{ARGS} RENAME TO onboard")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.onboard{ARGS} TO easehr_mfa")
    op.execute("DROP FUNCTION public.invited_email(text)")
    op.execute("ALTER TABLE public.organisations DROP COLUMN require_join_keys")
