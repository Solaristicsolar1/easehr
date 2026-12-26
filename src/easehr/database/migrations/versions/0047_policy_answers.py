"""Separate opt-in, scoped access checks and quota for external policy answers."""

from alembic import op

revision = "0047_policy_answers"
down_revision = "0046_policy_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.file_rules ADD COLUMN policy_ai boolean NOT NULL DEFAULT false
            CHECK (NOT policy_ai OR policy_search)
    """)
    op.execute("""
        CREATE FUNCTION public.file_preferences(sid uuid, org uuid, step text, rev integer,
            policies_on boolean, search_on boolean, cvs_on boolean, photos_on boolean,
            directory_on boolean, category text, asset uuid, application uuid, ai_on boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE result jsonb; enabled boolean;
        BEGIN
            IF step NOT IN ('view','configure','read') OR
                (step='configure' AND ai_on AND search_on IS NOT TRUE) THEN RETURN NULL; END IF;
            result:=public.file_access(sid,org,step,rev,policies_on,search_on,cvs_on,
                photos_on,directory_on,category,asset,application);
            IF result IS NULL OR step='read' THEN RETURN result; END IF;
            IF step='configure' AND ai_on THEN
                UPDATE public.file_rules SET policy_ai=true
                    WHERE organisation_id=org AND version=rev+1;
            END IF;
            SELECT policy_ai INTO enabled FROM public.file_rules
                WHERE organisation_id=org AND version=(result->>'version')::integer;
            RETURN result || jsonb_build_object('policy_ai',coalesce(enabled,false));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.policy_answer_gate(sid uuid,org uuid,assets uuid[],reserve boolean)
        RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE rev integer; person uuid; asset uuid;
        BEGIN
            IF public.policy_sources(sid,org,NULL,true) IS NULL THEN RETURN NULL; END IF;
            SELECT CASE WHEN policy_ai THEN version END INTO rev FROM public.file_rules
                WHERE organisation_id=org ORDER BY version DESC LIMIT 1;
            IF rev IS NULL THEN RETURN NULL; END IF;
            IF assets IS NULL AND reserve IS FALSE THEN RETURN rev; END IF;
            IF assets IS NULL OR cardinality(assets) NOT BETWEEN 1 AND 5 THEN RETURN NULL; END IF;
            FOREACH asset IN ARRAY assets LOOP
                IF asset IS NULL OR public.file_access(sid,org,'retrieve',NULL,NULL,NULL,NULL,
                    NULL,NULL,'policy',asset,NULL) IS NULL THEN RETURN NULL; END IF;
            END LOOP;
            IF reserve THEN
                SELECT user_id INTO person FROM public.login_sessions WHERE id=sid;
                IF person IS NULL THEN RETURN NULL; END IF;
                IF NOT public.take_verification_slot(sha256('policy-user'::bytea || uuid_send(org)
                    || uuid_send(person)),3,interval '1 minute')
                    OR NOT public.take_verification_slot(sha256('policy-org'::bytea || uuid_send(org)),30,interval '1 day')
                    THEN RETURN 0; END IF;
            END IF;
            RETURN rev;
        END $$
    """)
    for fn in (
        "public.file_preferences(uuid,uuid,text,integer,boolean,boolean,boolean,boolean,boolean,text,uuid,uuid,boolean)",
        "public.policy_answer_gate(uuid,uuid,uuid[],boolean)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve company AI consent history.")
