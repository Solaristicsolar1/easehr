"""Scope delegated tasks and let owners review position requests and pause AI."""

from alembic import op
from sqlalchemy import text

revision = "0070_scoped_tasks"
down_revision = "0069_company_access"
branch_labels = None
depends_on = None

OLD = "public.job_access(uuid,uuid,text,uuid,uuid,text,text[],text,text)"
SIGNATURE = OLD[:-1] + ",text,boolean,uuid)"
GATE = "AND m.organisation_id=org AND (m.role IN ('hr','root_owner')"
SWITCH = (
    "AND EXISTS(SELECT FROM public.organisations WHERE id=org AND vacancy_ai_enabled) "
    + GATE
)


def change_gate(before, after):
    db = op.get_bind()
    source = db.scalar(
        text(
            "SELECT pg_get_functiondef('public.vacancy_draft_gate(uuid,uuid,uuid,text)'::regprocedure)"
        )
    )
    if source.count(before) != 1:
        raise RuntimeError("Invalid vacancy gate")
    db.exec_driver_sql(source.replace(before, after))


def upgrade():
    op.execute(
        "ALTER TABLE public.organisations ADD COLUMN vacancy_ai_enabled boolean NOT NULL DEFAULT true"
    )
    op.execute(
        "ALTER TABLE public.permission_log ADD COLUMN request_id uuid, ADD COLUMN scope jsonb"
    )
    op.execute(
        "ALTER TABLE public.access_policies ADD COLUMN department text, ADD COLUMN site text, ADD COLUMN review boolean NOT NULL DEFAULT false"
    )
    op.execute("""CREATE TABLE public.position_requests(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organisation_id uuid NOT NULL, member_id uuid NOT NULL,
        policy_id uuid NOT NULL, department text NOT NULL,title text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CONSTRAINT uq_position_requests_organisation_id_member_id_department_title UNIQUE(organisation_id,member_id,department,title),
        FOREIGN KEY(organisation_id,member_id,policy_id) REFERENCES public.policy_grants(organisation_id,member_id,policy_id) ON DELETE CASCADE)""")
    op.execute("ALTER TABLE public.position_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.position_requests FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute(f"REVOKE EXECUTE ON FUNCTION {OLD} FROM easehr_mfa")
    change_gate(GATE, SWITCH)
    op.execute("""
    CREATE FUNCTION public.job_access(sid uuid,org uuid,op_name text,policy uuid,target uuid,
       title_text text,permissions text[],dept text,job text,branch text,review boolean,ticket uuid)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    DECLARE viewer public.memberships%ROWTYPE; available text[]; result jsonb;
      queued boolean:=false; chosen uuid; pending public.position_requests%ROWTYPE;
      allowed public.access_policies[];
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
      SELECT ARRAY(SELECT p FROM public.policy_grants g JOIN public.access_policies p USING(organisation_id)
        WHERE g.organisation_id=org AND g.member_id=viewer.id AND p.id=g.policy_id) INTO allowed;
      SELECT ARRAY(SELECT DISTINCT r FROM unnest(allowed) p CROSS JOIN LATERAL unnest(p.rights) r ORDER BY r)
        INTO available;
      IF op_name='position' THEN
        SELECT p.id,p.review INTO chosen,queued FROM unnest(allowed) p
          WHERE 'positions.create'=ANY(p.rights) AND (p.department IS NULL OR p.department=dept)
          ORDER BY p.review,p.id LIMIT 1;
        IF NOT FOUND OR dept IS NULL OR job IS NULL OR
            length(btrim(dept)) NOT BETWEEN 1 AND 80 OR length(btrim(job)) NOT BETWEEN 1 AND 100 OR
            NOT public.take_verification_slot(sha256(convert_to('positions:'||org::text,'UTF8')),30,interval '1 hour')
            THEN RETURN NULL; END IF;
        policy:=chosen;
        IF queued THEN
          INSERT INTO public.position_requests(organisation_id,member_id,policy_id,department,title)
          VALUES(org,viewer.id,chosen,dept,job) ON CONFLICT DO NOTHING RETURNING id INTO ticket;
        ELSE
          INSERT INTO public.positions(organisation_id,department,title) VALUES(org,dept,job) ON CONFLICT DO NOTHING;
        END IF;
        IF NOT FOUND THEN RETURN NULL; END IF;
      ELSIF op_name IS DISTINCT FROM 'view' THEN
        IF viewer.role<>'root_owner' THEN RETURN NULL; END IF;
        IF op_name IN ('pause','resume') THEN
          UPDATE public.organisations SET vacancy_ai_enabled=(op_name='resume') WHERE id=org;
        ELSIF op_name IN ('approve','reject') THEN
          SELECT q.* INTO pending FROM public.position_requests q
            JOIN public.memberships m ON m.organisation_id=q.organisation_id AND m.id=q.member_id
            JOIN public.users u ON u.id=m.user_id
            WHERE q.organisation_id=org AND q.id=ticket AND m.id<>viewer.id
              AND (op_name='reject' OR (NOT m.suspended AND m.terminated_at IS NULL
              AND u.email_verified_at IS NOT NULL AND u.disabled_at IS NULL)) FOR UPDATE OF q FOR SHARE OF m,u;
          IF NOT FOUND THEN RETURN NULL; END IF;
          IF op_name='approve' THEN
            INSERT INTO public.positions(organisation_id,department,title)
              VALUES(org,pending.department,pending.title) ON CONFLICT DO NOTHING;
            IF NOT FOUND THEN RETURN NULL; END IF;
          END IF;
          policy:=pending.policy_id; target:=pending.member_id;
          DELETE FROM public.position_requests WHERE organisation_id=org AND id=ticket;
        ELSIF op_name='create' AND permissions IS NOT NULL AND title_text IS NOT NULL THEN
          IF (dept IS NOT NULL AND ('vacancy.draft'=ANY(permissions) OR NOT EXISTS(
            SELECT FROM public.positions WHERE organisation_id=org AND active AND department=dept)))
            OR (branch IS NOT NULL AND (dept IS NOT NULL OR permissions<>ARRAY['people.count'] OR NOT EXISTS(
            SELECT FROM public.locations WHERE organisation_id=org AND active AND code=branch AND kind NOT IN ('country','region'))))
            OR (review AND NOT 'positions.create'=ANY(permissions)) THEN RETURN NULL; END IF;
          INSERT INTO public.access_policies(organisation_id,label,rights,department,site,review)
            VALUES(org,btrim(title_text),permissions,dept,branch,review) ON CONFLICT DO NOTHING RETURNING id INTO policy;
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
        INSERT INTO public.permission_log(organisation_id,actor,operation,member_id,policy_id,rights,request_id,scope)
          VALUES(org,viewer.user_id,op_name,target,policy,permissions,ticket,
          CASE WHEN op_name='create' THEN jsonb_build_object('department',dept,'site',branch,'review',review) END);
      END IF;
      result:=jsonb_build_object('rights',available);
      IF queued THEN result:=result||jsonb_build_object('queued',true); END IF;
      IF viewer.role='root_owner' THEN
        RETURN result || jsonb_build_object(
          'ai_enabled',(SELECT vacancy_ai_enabled FROM public.organisations WHERE id=org),
          'departments',ARRAY(SELECT DISTINCT department FROM public.positions WHERE organisation_id=org AND active ORDER BY department),
          'sites',ARRAY(SELECT jsonb_build_object('code',code,'name',name) FROM public.locations
             WHERE organisation_id=org AND active AND kind NOT IN ('country','region') ORDER BY name,code),
          'requests',ARRAY(SELECT jsonb_build_object('id',id,'member',member_id,'department',department,'title',title)
             FROM public.position_requests WHERE organisation_id=org ORDER BY created_at,id),
          'policies',ARRAY(
          SELECT jsonb_build_object('id',p.id,'name',p.label,'rights',p.rights,'department',p.department,'site',p.site,'review',p.review,'members',ARRAY(
            SELECT g.member_id FROM public.policy_grants g WHERE g.organisation_id=org AND g.policy_id=p.id))
          FROM public.access_policies p WHERE p.organisation_id=org ORDER BY p.label));
      END IF;
      IF cardinality(allowed)>0 THEN
        result:=result||jsonb_build_object('ai_enabled',(SELECT vacancy_ai_enabled FROM public.organisations WHERE id=org),'grants',ARRAY(SELECT jsonb_build_object(
          'id',p.id,'name',p.label,'rights',p.rights,'department',p.department,'site',p.site,'review',p.review)
          FROM unnest(allowed) p ORDER BY p.label));
      END IF;
      IF 'people.count'=ANY(available) THEN result:=result||jsonb_build_object('people',(
        SELECT count(*) FROM public.memberships m WHERE m.organisation_id=org AND NOT m.suspended AND m.terminated_at IS NULL
          AND EXISTS(SELECT FROM unnest(allowed) p WHERE 'people.count'=ANY(p.rights)
            AND (p.department IS NULL OR EXISTS(SELECT FROM public.positions j WHERE j.organisation_id=org
              AND j.id=m.position_id AND j.active AND j.department=p.department))
            AND (p.site IS NULL OR EXISTS(
              SELECT FROM (SELECT * FROM public.attendance_assignments a
                WHERE a.organisation_id=org AND a.member_id=m.id ORDER BY a.version DESC LIMIT 1) latest
              JOIN public.locations l ON l.organisation_id=org AND l.code=latest.site AND l.version=latest.site_version AND l.active
              WHERE latest.site=p.site AND latest.policy_version=(SELECT CASE WHEN mode<>'off' THEN version END
                FROM public.attendance_policies WHERE organisation_id=org ORDER BY version DESC LIMIT 1)))))); END IF;
      IF 'positions.read'=ANY(available) THEN result:=result||jsonb_build_object('positions',ARRAY(
        SELECT jsonb_build_object('department',department,'title',title) FROM public.positions j
        WHERE organisation_id=org AND active AND EXISTS(SELECT FROM unnest(allowed) p
          WHERE 'positions.read'=ANY(p.rights) AND (p.department IS NULL OR p.department=j.department))
          ORDER BY department,title LIMIT 100)); END IF;
      RETURN result;
    END $$""")
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO easehr_mfa")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM public.permission_log WHERE request_id IS NOT NULL OR scope IS NOT NULL OR operation IN ('pause','resume')) THEN
        RAISE EXCEPTION 'Cannot safely remove scoped permissions'; END IF; END $$""")
    change_gate(SWITCH, GATE)
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.execute(f"GRANT EXECUTE ON FUNCTION {OLD} TO easehr_mfa")
    op.execute("DROP TABLE public.position_requests")
    op.execute(
        "ALTER TABLE public.access_policies DROP COLUMN department,DROP COLUMN site,DROP COLUMN review"
    )
    op.execute(
        "ALTER TABLE public.permission_log DROP COLUMN request_id,DROP COLUMN scope"
    )
    op.execute("ALTER TABLE public.organisations DROP COLUMN vacancy_ai_enabled")
