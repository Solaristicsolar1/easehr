"""Owner-controlled local triage of pending policy events."""

from alembic import op

revision = "0049_policy_supervisor"
down_revision = "0048_policy_impact"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.file_rules ADD COLUMN policy_monitor boolean NOT NULL DEFAULT false
            CHECK (NOT policy_monitor OR policies)
    """)
    op.execute("""
        ALTER TABLE public.policy_versions
            ADD COLUMN guidance text CHECK(guidance IN ('dates','overlap','signer','security','owner')),
            ADD COLUMN guided_at timestamptz,
            ADD COLUMN guidance_revision integer
    """)
    op.execute("""
        CREATE FUNCTION public.monitor_preferences(sid uuid, org uuid, step text, rev integer,
            policies_on boolean, search_on boolean, cvs_on boolean, photos_on boolean,
            directory_on boolean, category text, asset uuid, application uuid, ai_on boolean,
            monitor_on boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE result jsonb; enabled boolean;
        BEGIN
            IF step='configure' AND monitor_on AND policies_on IS NOT TRUE THEN RETURN NULL; END IF;
            result:=public.file_preferences(sid,org,step,rev,policies_on,search_on,cvs_on,
                photos_on,directory_on,category,asset,application,ai_on);
            IF result IS NULL OR step='read' THEN RETURN result; END IF;
            IF step='configure' AND monitor_on THEN
                UPDATE public.file_rules SET policy_monitor=true
                    WHERE organisation_id=org AND version=rev+1;
            END IF;
            SELECT policy_monitor INTO enabled FROM public.file_rules
                WHERE organisation_id=org AND version=(result->>'version')::integer;
            RETURN result || jsonb_build_object('policy_monitor',coalesce(enabled,false));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.policy_signals(p public.policy_versions)
        RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object(
                'late',coalesce(p.starts_on<today,false) OR coalesce(p.expires_on<=today,false),
                'overlap', public.policy_conflict(p,statement_timestamp()),
                'invalid',p.endorsed_by IS NOT NULL AND NOT EXISTS(
                    SELECT FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=p.organisation_id AND m.user_id=p.endorsed_by
                    AND m.site_epoch=p.endorsed_epoch AND m.role='admin' AND m.security_reviewer
                    AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                    AND u.email_verified_at IS NOT NULL),
                'security',p.review_route<>'owner' AND p.endorsed_by IS NULL)
            FROM (SELECT (statement_timestamp() AT TIME ZONE 'UTC')::date today) d
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.expected_guidance(flags jsonb)
        RETURNS text LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT CASE WHEN (flags->>'late')::boolean THEN 'dates'
                WHEN (flags->>'overlap')::boolean THEN 'overlap'
                WHEN (flags->>'invalid')::boolean THEN 'signer'
                WHEN (flags->>'security')::boolean THEN 'security' ELSE 'owner' END
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.next_policy_event() RETURNS TABLE(ticket uuid,rev integer,flags jsonb)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT p.file_id,f.version,public.policy_signals(p)
            FROM public.policy_versions p
            CROSS JOIN LATERAL (SELECT version,policy_monitor FROM public.file_rules
                WHERE organisation_id=p.organisation_id ORDER BY version DESC LIMIT 1) f
            WHERE p.status='pending' AND f.policy_monitor AND
                (p.guidance_revision IS DISTINCT FROM f.version OR
                 p.guidance IS DISTINCT FROM public.expected_guidance(public.policy_signals(p)))
            ORDER BY p.submitted_at,p.file_id LIMIT 1 FOR UPDATE OF p SKIP LOCKED
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.guide_policy(ticket uuid,rev integer,destination text)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.policy_versions p SET guidance=destination,guidance_revision=rev,
                guided_at=clock_timestamp()
            WHERE p.file_id=ticket AND p.status='pending'
                AND (p.guidance IS DISTINCT FROM destination OR p.guidance_revision IS DISTINCT FROM rev)
                AND rev=(SELECT CASE WHEN policy_monitor THEN version END FROM public.file_rules
                    WHERE organisation_id=p.organisation_id ORDER BY version DESC LIMIT 1)
                AND destination=public.expected_guidance(public.policy_signals(p));
            RETURN FOUND;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.policy_activity(sid uuid,org uuid) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE rev integer;
        BEGIN
            SELECT CASE WHEN policy_monitor THEN version END INTO rev FROM public.file_rules
                WHERE organisation_id=org ORDER BY version DESC LIMIT 1;
            IF rev IS NULL THEN RETURN NULL; END IF;
            -- Only HR and Root Owners receive a workflow object from the library gate.
            IF jsonb_typeof(public.company_policies(sid,org,'list',NULL,NULL,NULL,NULL,
                NULL,NULL,NULL,NULL,NULL)->'workflow') IS DISTINCT FROM 'object' THEN RETURN NULL; END IF;
            RETURN coalesce((SELECT jsonb_object_agg(p.file_id,jsonb_build_object(
                'next',p.guidance,'at',p.guided_at)) FROM public.policy_versions p
                WHERE p.organisation_id=org AND p.status='pending' AND p.guidance_revision=rev
                AND p.guidance=public.expected_guidance(public.policy_signals(p))),'{}'::jsonb);
        END $$
    """)
    for fn, role in (
        ("policy_signals(public.policy_versions)", None),
        ("expected_guidance(jsonb)", None),
        ("next_policy_event()", "easehr_runtime"),
        ("guide_policy(uuid,integer,text)", "easehr_runtime"),
        ("policy_activity(uuid,uuid)", "easehr_mfa"),
        (
            "monitor_preferences(uuid,uuid,text,integer,boolean,boolean,boolean,boolean,boolean,text,uuid,uuid,boolean,boolean)",
            "easehr_mfa",
        ),
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        if role:
            op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO {role}")


def downgrade() -> None:
    raise RuntimeError("Preserve the owner's policy monitoring preferences.")
