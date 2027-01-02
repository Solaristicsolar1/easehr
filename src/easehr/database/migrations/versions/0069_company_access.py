"""One company per account and explicit, tenant-scoped job permissions."""

from alembic import op
from sqlalchemy import text

revision = "0069_company_access"
down_revision = "0068_authenticator"
branch_labels = None
depends_on = None

JOIN = "IF action_name IN ('accept','preview') THEN"
GUARD = (
    """IF action_name IN ('accept','preview') AND EXISTS(
            SELECT FROM public.memberships m WHERE m.user_id=person
        ) THEN RETURN NULL; END IF;
        """
    + JOIN
)
# The core has two invitation branches. Only guard the first, after locking the user.
ANCHOR = (
    "FOR UPDATE OF u;\n            IF NOT FOUND THEN RETURN NULL; END IF;\n            "
)
SIGNATURE = "public.job_access(uuid,uuid,text,uuid,uuid,text,text[],text,text)"


def replace_gate(name, old, new):
    db = op.get_bind()
    definition = db.execute(
        text("""
        SELECT pg_catalog.pg_get_functiondef(p.oid)
        FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON p.pronamespace=n.oid
        WHERE n.nspname='public' AND p.proname=:name AND p.proowner=current_user::regrole
    """),
        {"name": name},
    ).scalar_one()
    if definition.count(old) != 1:
        raise RuntimeError("Unexpected company registration gate")
    db.exec_driver_sql(definition.replace(old, new))


BASE_ROLES = "m.role IN ('hr','root_owner') AND NOT m.suspended"
DRAFT_ROLES = """(m.role IN ('hr','root_owner') OR EXISTS(
          SELECT FROM public.policy_grants g JOIN public.access_policies p ON
            p.organisation_id=g.organisation_id AND p.id=g.policy_id
          WHERE g.organisation_id=org AND g.member_id=m.id AND 'vacancy.draft'=ANY(p.rights)
        )) AND NOT m.suspended"""


def upgrade():
    replace_gate("onboard_core", ANCHOR + JOIN, ANCHOR + GUARD)
    replace_gate(
        "can_found", "m.user_id=u.id AND m.role='root_owner'", "m.user_id=u.id"
    )
    op.execute("""
    CREATE TABLE public.access_policies(
      organisation_id uuid NOT NULL REFERENCES public.organisations(id),
      id uuid NOT NULL DEFAULT gen_random_uuid(), label text NOT NULL CHECK(length(btrim(label)) BETWEEN 1 AND 60),
      rights text[] NOT NULL CHECK(cardinality(rights) BETWEEN 1 AND 4 AND
        rights <@ ARRAY['people.count','positions.read','positions.create','vacancy.draft']::text[]),
      PRIMARY KEY(organisation_id,id), CONSTRAINT uq_access_policies_organisation_id_label UNIQUE(organisation_id,label))
    """)
    op.execute("""
    CREATE TABLE public.policy_grants(
      organisation_id uuid NOT NULL, member_id uuid NOT NULL, policy_id uuid NOT NULL,
      PRIMARY KEY(organisation_id,member_id,policy_id),
      FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id) ON DELETE CASCADE,
      FOREIGN KEY(organisation_id,policy_id) REFERENCES public.access_policies(organisation_id,id) ON DELETE CASCADE)
    """)
    op.execute("""
    CREATE TABLE public.permission_log(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      organisation_id uuid NOT NULL, actor uuid NOT NULL, operation text NOT NULL,
      member_id uuid, policy_id uuid, rights text[], occurred_at timestamptz NOT NULL DEFAULT clock_timestamp())
    """)
    for table in ("access_policies", "policy_grants", "permission_log"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON public.{table} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
    op.execute("""
    CREATE FUNCTION public.clear_member_grants() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
    SET search_path=pg_catalog,pg_temp AS $$
    BEGIN
        DELETE FROM public.policy_grants WHERE organisation_id=OLD.organisation_id AND member_id=OLD.id;
        RETURN NEW;
    END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.clear_member_grants() FROM PUBLIC")
    op.execute("""CREATE TRIGGER clear_member_grants AFTER UPDATE OF suspended,terminated_at,role,user_id,position_id
        ON public.memberships FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*)
        EXECUTE FUNCTION public.clear_member_grants()""")
    op.execute("""
    CREATE FUNCTION public.job_access(sid uuid,org uuid,op_name text,policy uuid,target uuid,
       title_text text,permissions text[],dept text,job text)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    DECLARE viewer public.memberships%ROWTYPE; available text[]; result jsonb;
    BEGIN
      -- Serialize checks and writes with revocation for this tenant.
      IF op_name='view' THEN PERFORM FROM public.organisations WHERE id=org FOR SHARE;
      ELSE PERFORM FROM public.organisations WHERE id=org FOR UPDATE; END IF;
      SELECT m.* INTO viewer FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
        JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
        WHERE s.id=sid AND s.method='totp' AND s.created_at>clock_timestamp()-interval '5 minutes'
          AND s.last_seen>clock_timestamp()-interval '15 minutes' AND u.disabled_at IS NULL
          AND u.email_verified_at IS NOT NULL AND NOT m.suspended AND m.terminated_at IS NULL
          AND EXISTS(SELECT FROM public.memberships b JOIN public.users owner ON owner.id=b.user_id
            WHERE b.organisation_id=org AND b.role='root_owner' AND NOT b.suspended
              AND b.terminated_at IS NULL AND owner.disabled_at IS NULL AND owner.email_verified_at IS NOT NULL)
        FOR SHARE OF s,u,m;
      IF NOT FOUND THEN RETURN NULL; END IF;
      SELECT ARRAY(SELECT DISTINCT permission FROM public.policy_grants g
          JOIN public.access_policies p USING(organisation_id)
          CROSS JOIN LATERAL unnest(p.rights) permission
          WHERE g.organisation_id=org AND g.member_id=viewer.id AND p.id=g.policy_id ORDER BY permission)
        INTO available;
      IF op_name='position' THEN
        IF NOT ('positions.create'=ANY(available)) OR dept IS NULL OR job IS NULL OR
            length(btrim(dept)) NOT BETWEEN 1 AND 80 OR length(btrim(job)) NOT BETWEEN 1 AND 100 OR
            NOT public.take_verification_slot(sha256(convert_to('positions:'||org::text,'UTF8')),30,interval '1 hour')
            THEN RETURN NULL; END IF;
        INSERT INTO public.positions(organisation_id,department,title) VALUES(org,btrim(dept),btrim(job))
            ON CONFLICT DO NOTHING;
        IF NOT FOUND THEN RETURN NULL; END IF;
      ELSIF op_name IS DISTINCT FROM 'view' THEN
        IF viewer.role<>'root_owner' THEN RETURN NULL; END IF;
        IF op_name='create' AND permissions IS NOT NULL AND title_text IS NOT NULL THEN
          INSERT INTO public.access_policies(organisation_id,label,rights)
            VALUES(org,btrim(title_text),permissions) ON CONFLICT DO NOTHING RETURNING id INTO policy;
        ELSIF op_name='assign' THEN
          INSERT INTO public.policy_grants(organisation_id,member_id,policy_id)
            SELECT org,m.id,p.id FROM public.memberships m JOIN public.access_policies p ON p.organisation_id=m.organisation_id
            JOIN public.users u ON u.id=m.user_id WHERE m.organisation_id=org AND m.id=target AND p.id=policy
              AND m.role<>'root_owner' AND NOT m.suspended AND m.terminated_at IS NULL
              AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
            FOR SHARE OF m,u
            ON CONFLICT DO NOTHING;
        ELSIF op_name='revoke' THEN
          DELETE FROM public.policy_grants WHERE organisation_id=org AND member_id=target AND policy_id=policy;
        ELSIF op_name='delete' THEN
          DELETE FROM public.access_policies WHERE organisation_id=org AND id=policy;
        ELSE RETURN NULL; END IF;
        IF NOT FOUND THEN RETURN NULL; END IF;
      END IF;
      IF op_name<>'view' THEN
        INSERT INTO public.permission_log(organisation_id,actor,operation,member_id,policy_id,rights)
          VALUES(org,viewer.user_id,op_name,target,policy,permissions);
      END IF;
      result:=jsonb_build_object('rights',available);
      IF viewer.role='root_owner' THEN
        RETURN result || jsonb_build_object('policies',ARRAY(
          SELECT jsonb_build_object('id',p.id,'name',p.label,'rights',p.rights,'members',ARRAY(
            SELECT g.member_id FROM public.policy_grants g WHERE g.organisation_id=org AND g.policy_id=p.id))
          FROM public.access_policies p WHERE p.organisation_id=org ORDER BY p.label));
      END IF;
      IF 'people.count'=ANY(available) THEN result:=result||jsonb_build_object('people',(
        SELECT count(*) FROM public.memberships WHERE organisation_id=org AND NOT suspended AND terminated_at IS NULL)); END IF;
      IF 'positions.read'=ANY(available) THEN result:=result||jsonb_build_object('positions',ARRAY(
        SELECT jsonb_build_object('department',department,'title',title) FROM public.positions
        WHERE organisation_id=org AND active ORDER BY department,title LIMIT 100)); END IF;
      RETURN result;
    END $$""")
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO easehr_mfa")
    replace_gate("vacancy_draft_gate", BASE_ROLES, DRAFT_ROLES)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM public.permission_log) THEN
        RAISE EXCEPTION 'Preserve permission history before rolling back'; END IF; END $$""")
    replace_gate("vacancy_draft_gate", DRAFT_ROLES, BASE_ROLES)
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.execute("DROP TRIGGER clear_member_grants ON public.memberships")
    op.execute("DROP FUNCTION public.clear_member_grants()")
    op.execute(
        "DROP TABLE public.policy_grants, public.access_policies, public.permission_log"
    )
    replace_gate(
        "can_found", "m.user_id=u.id", "m.user_id=u.id AND m.role='root_owner'"
    )
    replace_gate("onboard_core", ANCHOR + GUARD, ANCHOR + JOIN)
