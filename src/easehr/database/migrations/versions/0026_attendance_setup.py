"""Opt-in company settings and versioned work arrangements."""

from alembic import op

revision = "0026_attendance_setup"
down_revision = "0025_contract_reminders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.attendance_policies(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            version integer NOT NULL, mode text NOT NULL CHECK(mode IN ('off','optional','required')),
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,version))
    """)
    op.execute("""
        CREATE TABLE public.attendance_assignments(
            organisation_id uuid NOT NULL,member_id uuid NOT NULL,version integer NOT NULL,
            policy_version integer NOT NULL, arrangement text NOT NULL
                CHECK(arrangement IN ('onsite','hybrid','remote','field','exempt')),
            site varchar(32) COLLATE "C",site_version integer,
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            FOREIGN KEY(organisation_id,policy_version) REFERENCES public.attendance_policies(organisation_id,version),
            FOREIGN KEY(organisation_id,site,site_version) REFERENCES public.location_events(organisation_id,code,version),
            CHECK((site IS NULL)=(site_version IS NULL)),
            CHECK((arrangement IN ('onsite','hybrid'))=(site IS NOT NULL)))
    """)
    op.execute("ALTER TABLE public.attendance_policies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.attendance_assignments ENABLE ROW LEVEL SECURITY")
    op.execute("""
        REVOKE ALL ON public.attendance_policies,public.attendance_assignments
        FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer
    """)
    op.execute("""
        CREATE FUNCTION public.attendance_setup(sid uuid,org uuid,step text,target uuid,
            expected integer,revision integer,choice text,location_code text,location_version integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; policy public.attendance_policies%ROWTYPE;
            assignment public.attendance_assignments%ROWTYPE; strong boolean;
            result jsonb; active_site boolean; person uuid;
        BEGIN
            IF step IS NULL OR step NOT IN ('view','policy','assign','site') THEN RETURN NULL; END IF;
            IF step IN ('policy','assign') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT s.user_id,s.bound_pair INTO person,strong FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id WHERE s.id=sid AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes' FOR SHARE OF u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO viewer FROM public.memberships WHERE organisation_id=org AND user_id=person
                AND NOT suspended FOR SHARE;
            IF NOT FOUND OR viewer.role NOT IN ('root_owner','hr','employee')
                OR (viewer.role<>'employee' AND strong IS NOT TRUE)
                OR NOT EXISTS(SELECT FROM public.memberships m JOIN public.users u ON m.user_id=u.id
                    WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL)
                THEN RETURN NULL; END IF;
            SELECT * INTO policy FROM public.attendance_policies WHERE organisation_id=org
                ORDER BY version DESC LIMIT 1;
            IF NOT FOUND THEN policy.mode:='off'; policy.version:=0; END IF;
            IF step='policy' THEN
                IF viewer.role<>'root_owner' OR policy.version IS DISTINCT FROM expected
                    OR choice IS NULL OR choice NOT IN ('off','optional','required') OR choice=policy.mode
                    THEN RETURN NULL; END IF;
                INSERT INTO public.attendance_policies(organisation_id,version,mode,actor)
                    VALUES(org,expected+1,choice,person) RETURNING * INTO policy;
            END IF;
            result:=jsonb_build_object('mode',policy.mode,'version',policy.version);
            IF step='site' THEN
                IF viewer.role<>'hr' OR policy.mode='off' THEN RETURN NULL; END IF;
                SELECT jsonb_build_object('code',code,'name',name,'version',version) INTO result
                    FROM public.locations WHERE organisation_id=org AND code=location_code
                    AND active AND kind NOT IN ('country','region');
                RETURN result;
            END IF;
            IF viewer.role='employee' THEN
                IF step<>'view' OR (target IS NOT NULL AND target<>viewer.id) THEN RETURN NULL; END IF;
                target:=viewer.id;
            ELSIF target IS NULL THEN
                IF step='assign' THEN RETURN NULL; END IF;
                RETURN result;
            ELSIF viewer.role<>'hr' THEN RETURN NULL;
            END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON m.user_id=u.id
                WHERE m.organisation_id=org AND m.id=target AND m.role='employee'
                AND NOT m.suspended AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO assignment FROM public.attendance_assignments
                WHERE organisation_id=org AND member_id=target ORDER BY version DESC LIMIT 1;
            IF step='assign' THEN
                IF viewer.role<>'hr' OR policy.mode='off' OR expected IS DISTINCT FROM policy.version
                    OR revision IS DISTINCT FROM coalesce(assignment.version,0)
                    OR choice IS NULL OR choice NOT IN ('onsite','hybrid','remote','field','exempt')
                    OR ((choice IN ('onsite','hybrid'))<>(location_code IS NOT NULL))
                    OR ((location_code IS NULL)<>(location_version IS NULL)) THEN RETURN NULL; END IF;
                IF location_code IS NOT NULL AND NOT EXISTS(SELECT FROM public.locations
                    WHERE organisation_id=org AND code=location_code AND version=location_version
                    AND active AND kind NOT IN ('country','region')) THEN RETURN NULL; END IF;
                INSERT INTO public.attendance_assignments(organisation_id,member_id,version,policy_version,
                    arrangement,site,site_version,actor)
                    VALUES(org,target,revision+1,expected,choice,location_code,location_version,person)
                    RETURNING * INTO assignment;
            END IF;
            IF policy.mode='off' THEN RETURN result; END IF;
            active_site:=assignment.site IS NULL OR EXISTS(SELECT FROM public.locations
                WHERE organisation_id=org AND code=assignment.site AND version=assignment.site_version AND active);
            RETURN result||jsonb_build_object('revision',coalesce(assignment.version,0),
                'arrangement',assignment.arrangement,'site',assignment.site,
                'review',assignment.version IS NULL OR assignment.policy_version<>policy.version OR NOT active_site);
        END $$
    """)
    signature = (
        "public.attendance_setup(uuid,uuid,text,uuid,integer,integer,text,text,integer)"
    )
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve attendance history with a reviewed forward migration.")
