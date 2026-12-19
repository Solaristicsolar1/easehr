"""Company-scoped employment records and two-person departures."""

from alembic import op

revision = "0018_workforce"
down_revision = "0017_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.memberships ADD employment_version integer NOT NULL DEFAULT 1,
            ADD paused_by uuid, ADD terminated_at timestamptz,
            ADD CHECK (paused_by IS NULL OR (suspended AND role='employee')),
            ADD CHECK (terminated_at IS NULL OR (paused_by IS NOT NULL AND suspended))
    """)
    op.execute("""
        CREATE TABLE public.employment_history(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, version integer NOT NULL,
            actor uuid, action varchar(16) NOT NULL, position_id uuid, manager_id uuid,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,version))
    """)
    op.execute("ALTER TABLE public.employment_history ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.employment_history FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    # Assigning an employee number or a job must not dispute an open MFA recovery.
    op.execute("DROP TRIGGER stop_recovery ON public.memberships")
    op.execute("""
        CREATE TRIGGER stop_recovery AFTER UPDATE OF organisation_id,id,user_id,display_name,
            role,suspended,security_reviewer,terminated_at OR DELETE ON public.memberships
            FOR EACH ROW EXECUTE FUNCTION public.stop_recovery()
    """)
    op.execute("""
        UPDATE public.memberships SET employee_number='E-'||left(replace(gen_random_uuid()::text,'-',''),16)
        WHERE employee_number IS NULL
    """)
    op.execute("""
        INSERT INTO public.employment_history(organisation_id,member_id,version,action,position_id,manager_id)
        SELECT organisation_id,id,1,'baseline',position_id,manager_id FROM public.memberships
    """)
    op.execute("""
        CREATE FUNCTION public.start_employment() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF NEW.employee_number IS NULL THEN
                NEW.employee_number:='E-'||left(replace(gen_random_uuid()::text,'-',''),16);
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.record_join() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            INSERT INTO public.employment_history(organisation_id,member_id,version,action,position_id,manager_id)
                VALUES(NEW.organisation_id,NEW.id,1,'joined',NEW.position_id,NEW.manager_id);
            RETURN NULL;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.start_employment(),public.record_join() FROM PUBLIC"
    )
    op.execute(
        "CREATE TRIGGER number_employee BEFORE INSERT ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.start_employment()"
    )
    op.execute(
        "CREATE TRIGGER record_join AFTER INSERT ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.record_join()"
    )
    op.execute("""
        CREATE FUNCTION public.workforce(sid uuid, org uuid, operation text, target uuid,
            expected integer, job uuid, supervisor uuid, after_id uuid) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; subject public.memberships%ROWTYPE;
            person uuid; strong boolean; privileged boolean; own boolean; result jsonb;
        BEGIN
            IF operation NOT IN ('list','profile','assign','suspend','restore','terminate')
                OR operation IS NULL THEN RETURN NULL; END IF;
            IF operation NOT IN ('list','profile') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
                IF NOT FOUND THEN RETURN NULL; END IF;
            END IF;
            SELECT s.user_id,s.bound_pair INTO person,strong FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO viewer FROM public.memberships WHERE organisation_id=org AND user_id=person
                AND NOT suspended FOR SHARE;
            IF NOT FOUND OR NOT EXISTS(SELECT FROM public.memberships b JOIN public.users u ON u.id=b.user_id
                WHERE b.organisation_id=org AND b.role='root_owner' AND NOT b.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL) THEN RETURN NULL; END IF;
            privileged:=strong AND viewer.role IN ('root_owner','hr');
            IF operation='list' THEN
                RETURN jsonb_build_object('scope',CASE WHEN privileged THEN viewer.role
                    WHEN strong AND viewer.role='manager' THEN 'team' ELSE 'self' END,
                    'members',coalesce((SELECT jsonb_agg(entry ORDER BY mid) FROM (
                        SELECT m.id mid,jsonb_build_object('id',m.id,'name',m.display_name,
                            'state',CASE WHEN m.terminated_at IS NOT NULL THEN 'terminated'
                                WHEN m.suspended THEN 'suspended' ELSE 'active' END) entry
                        FROM public.memberships m WHERE m.organisation_id=org
                        AND (after_id IS NULL OR m.id>after_id)
                        AND (m.id=viewer.id OR (privileged AND m.role='employee') OR
                            (strong AND viewer.role='manager' AND m.manager_id=viewer.id AND NOT m.suspended))
                        ORDER BY m.id LIMIT 100) page),'[]'::jsonb));
            END IF;
            SELECT * INTO subject FROM public.memberships WHERE organisation_id=org AND id=target FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            own:=viewer.id=target;
            IF operation='profile' THEN
                IF NOT (own OR (privileged AND subject.role='employee') OR
                    (strong AND viewer.role='manager' AND subject.manager_id IS NOT DISTINCT FROM viewer.id
                    AND NOT subject.suspended)) THEN RETURN NULL; END IF;
                result:=jsonb_build_object('id',target,'name',subject.display_name,
                    'state',CASE WHEN subject.terminated_at IS NOT NULL THEN 'terminated'
                        WHEN subject.suspended THEN 'suspended' ELSE 'active' END,
                    'position',(SELECT jsonb_build_object('department',department,'title',title)
                        FROM public.positions WHERE organisation_id=org AND id=subject.position_id),
                    'manager',(SELECT display_name FROM public.memberships WHERE organisation_id=org
                        AND id=subject.manager_id AND NOT suspended));
                IF own THEN
                    result:=result||jsonb_build_object('email',(SELECT email FROM public.users WHERE id=person));
                END IF;
                IF own OR privileged THEN
                    result:=result||jsonb_build_object('number',subject.employee_number,
                        'version',subject.employment_version,'terminated_at',subject.terminated_at,
                        'history',(SELECT jsonb_agg(jsonb_build_object('action',h.action,'at',h.occurred_at,
                            'department',p.department,'title',p.title,'manager',m.display_name) ORDER BY h.version DESC)
                            FROM public.employment_history h
                            LEFT JOIN public.positions p ON p.organisation_id=h.organisation_id AND p.id=h.position_id
                            LEFT JOIN public.memberships m ON m.organisation_id=h.organisation_id AND m.id=h.manager_id
                            WHERE h.organisation_id=org AND h.member_id=target));
                END IF;
                IF NOT own AND privileged AND subject.terminated_at IS NULL THEN
                    IF viewer.role='hr' AND NOT subject.suspended THEN
                        result:=result||jsonb_build_object('edit',true,'position_id',subject.position_id,
                            'manager_id',subject.manager_id,
                            'positions',coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'department',department,
                                'title',title) ORDER BY department,title) FROM public.positions
                                WHERE organisation_id=org AND active),'[]'::jsonb),
                            'managers',coalesce((SELECT jsonb_agg(jsonb_build_object('id',m.id,'name',m.display_name)
                                ORDER BY m.display_name,m.id) FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                                WHERE m.organisation_id=org AND m.role='manager' AND NOT m.suspended
                                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL),'[]'::jsonb));
                    ELSIF viewer.role='root_owner' AND subject.paused_by IS NOT NULL AND subject.paused_by<>person THEN
                        result:=result||jsonb_build_object('review',true);
                    END IF;
                END IF;
                INSERT INTO public.company_events(actor,organisation_id,action,allowed) VALUES(person,org,'profile',true);
                RETURN result;
            END IF;
            IF NOT privileged OR own OR subject.role<>'employee' OR subject.terminated_at IS NOT NULL
                OR subject.employment_version IS DISTINCT FROM expected THEN RETURN NULL; END IF;
            IF operation='assign' AND viewer.role='hr' AND NOT subject.suspended THEN
                IF (job IS NOT DISTINCT FROM subject.position_id AND supervisor IS NOT DISTINCT FROM subject.manager_id)
                    OR NOT EXISTS(SELECT FROM public.positions WHERE organisation_id=org AND id=job AND active FOR SHARE)
                    THEN RETURN NULL; END IF;
                IF supervisor IS NOT NULL THEN
                    PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                        WHERE m.organisation_id=org AND m.id=supervisor AND m.role='manager' AND NOT m.suspended
                        AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                    IF NOT FOUND THEN RETURN NULL; END IF;
                END IF;
                UPDATE public.memberships SET position_id=job,manager_id=supervisor,employment_version=expected+1
                    WHERE organisation_id=org AND id=target RETURNING * INTO subject;
            ELSIF operation='suspend' AND viewer.role='hr' AND NOT subject.suspended THEN
                UPDATE public.memberships SET suspended=true,paused_by=person,employment_version=expected+1
                    WHERE organisation_id=org AND id=target RETURNING * INTO subject;
            ELSIF viewer.role='root_owner' AND subject.suspended AND subject.paused_by<>person THEN
                IF operation='restore' THEN
                    PERFORM FROM public.users WHERE id=subject.user_id AND disabled_at IS NULL
                        AND email_verified_at IS NOT NULL FOR UPDATE;
                    IF NOT FOUND THEN RETURN NULL; END IF;
                    DELETE FROM public.login_sessions WHERE user_id=subject.user_id;
                    DELETE FROM public.passkey_challenges WHERE user_id=subject.user_id;
                    UPDATE public.memberships SET suspended=false,paused_by=NULL,employment_version=expected+1
                        WHERE organisation_id=org AND id=target RETURNING * INTO subject;
                ELSIF operation='terminate' THEN
                    PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                        WHERE m.organisation_id=org AND m.user_id=subject.paused_by AND m.role='hr'
                        AND NOT m.suspended AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                        FOR SHARE OF m,u;
                    IF NOT FOUND THEN RETURN NULL; END IF;
                    UPDATE public.memberships SET terminated_at=clock_timestamp(),employment_version=expected+1
                        WHERE organisation_id=org AND id=target RETURNING * INTO subject;
                ELSE RETURN NULL; END IF;
            ELSE RETURN NULL; END IF;
            INSERT INTO public.employment_history(organisation_id,member_id,version,actor,action,position_id,manager_id)
                VALUES(org,target,subject.employment_version,person,operation,subject.position_id,subject.manager_id);
            RETURN jsonb_build_object('version',subject.employment_version);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.workforce(uuid,uuid,text,uuid,integer,uuid,uuid,uuid) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.workforce(uuid,uuid,text,uuid,integer,uuid,uuid,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError(
        "A downgrade would discard employment history. Use a reviewed forward migration."
    )
