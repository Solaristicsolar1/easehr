"""Separate privileged invitation proposals from owner approval."""

from alembic import op

revision = "0017_governance"
down_revision = "0016_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE public.company_events ADD invitation_id uuid, ADD operator_name text"
    )
    op.execute(
        "ALTER TABLE public.organisations ADD reviewer_established boolean NOT NULL DEFAULT false"
    )
    op.execute("""
        UPDATE public.organisations o SET reviewer_established=true
        WHERE EXISTS(SELECT FROM public.memberships WHERE organisation_id=o.id AND security_reviewer)
           OR EXISTS(SELECT FROM public.invitations WHERE organisation_id=o.id AND role='security' AND state='accepted')
    """)
    op.execute("""
        UPDATE public.invitations SET state='cancelled',fingerprint=NULL
        WHERE role<>'employee' AND state IN ('requested','sent')
    """)
    op.execute("""
        ALTER TABLE public.invitations ADD CONSTRAINT independent_privileged_approval
            CHECK(state<>'sent' OR role='employee' OR issuer<>approver)
    """)
    op.execute("DROP TRIGGER stop_onboarding ON public.memberships")
    op.execute("""
        CREATE TRIGGER stop_onboarding AFTER UPDATE OF role,suspended,user_id,organisation_id,security_reviewer
        OR DELETE ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.invalidate_onboarding()
    """)
    # Offline, invoker rights only. No application account may appoint a reviewer.
    op.execute("""
        CREATE FUNCTION public.first_reviewer(org uuid, candidate uuid, expected_email text)
        RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            PERFORM FROM public.organisations WHERE id=org AND domain IS NOT NULL
                AND NOT reviewer_established FOR UPDATE;
            IF NOT FOUND OR EXISTS(SELECT FROM public.memberships WHERE organisation_id=org AND security_reviewer)
                THEN RETURN false; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN false; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.user_id=candidate AND m.role='employee'
                AND NOT m.suspended AND lower(u.email)=lower(expected_email)
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR UPDATE OF m,u;
            IF NOT FOUND OR EXISTS(SELECT FROM public.recovery_cases WHERE user_id=candidate
                AND state NOT IN ('complete','cancelled')) THEN RETURN false; END IF;
            PERFORM FROM public.login_sessions WHERE user_id=candidate AND bound_pair
                AND created_at>clock_timestamp()-interval '5 minutes' FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            UPDATE public.organisations SET reviewer_established=true WHERE id=org;
            UPDATE public.memberships SET role='admin',security_reviewer=true,manager_id=NULL
                WHERE organisation_id=org AND user_id=candidate;
            DELETE FROM public.login_sessions WHERE user_id=candidate;
            DELETE FROM public.passkey_challenges WHERE user_id=candidate;
            INSERT INTO public.company_events(actor,organisation_id,action,allowed,operator_name)
                VALUES(candidate,org,'first_reviewer',true,session_user);
            RETURN true;
        END $$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION public.first_reviewer(uuid,uuid,text)
        FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION public.onboard(sid uuid, action_name text, org uuid, item uuid,
            label text, dept text, job text, address text, requested_role text,
            manager uuid, proof bytea) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; mailbox text; strong boolean; host text; boss uuid;
            registration public.company_requests%ROWTYPE; invite public.invitations%ROWTYPE;
            staff text; result jsonb; emp text; company text; stamp timestamptz;
        BEGIN
            stamp:=clock_timestamp();
            SELECT u.id,lower(u.email),s.bound_pair INTO person,mailbox,strong
            FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
            WHERE s.id=sid AND u.email_verified_at IS NOT NULL AND u.disabled_at IS NULL
              AND s.created_at>stamp-interval '5 minutes' AND s.last_seen>stamp-interval '15 minutes'
            FOR UPDATE OF u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF action_name IN ('accept','preview') THEN
                SELECT organisation_id INTO org FROM public.invitations WHERE fingerprint=proof
                    AND email=mailbox AND state='sent';
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF NOT strong THEN RETURN NULL;
            END IF;
            IF action_name='register' THEN
                host:=split_part(mailbox,'@',2);
                IF mailbox='postmaster@'||host OR EXISTS(SELECT FROM public.organisations WHERE domain=host)
                  OR NOT public.take_verification_slot(sha256(convert_to('domain:'||host,'UTF8')),1,interval '1 minute')
                  THEN RETURN NULL; END IF;
                DELETE FROM public.company_requests WHERE applicant=person OR expires_at<=stamp;
                INSERT INTO public.company_requests VALUES(person,host,job,label,proof,stamp+interval '30 minutes');
                RETURN jsonb_build_object('send_to','postmaster@'||host,'name',job,'applicant',mailbox);
            ELSIF action_name='verify' THEN
                DELETE FROM public.company_requests WHERE applicant=person AND fingerprint=proof
                    AND domain=split_part(mailbox,'@',2) AND expires_at>stamp RETURNING * INTO registration;
                IF NOT FOUND THEN RETURN NULL; END IF;
                INSERT INTO public.organisations(name,domain) VALUES(registration.name,registration.domain)
                    ON CONFLICT DO NOTHING RETURNING id INTO org;
                IF NOT FOUND THEN RETURN NULL; END IF;
                INSERT INTO public.memberships(organisation_id,user_id,role,display_name,employee_number)
                    VALUES(org,person,'root_owner',registration.display_name,'E-000001');
                INSERT INTO public.company_events(actor,organisation_id,action,allowed) VALUES(person,org,'company_created',true);
                DELETE FROM public.login_sessions WHERE user_id=person AND id<>sid;
                DELETE FROM public.passkey_challenges WHERE user_id=person;
                RETURN jsonb_build_object('organisation_id',org,'role','root_owner','employee_number','E-000001');
            END IF;
            SELECT name,domain INTO company,host FROM public.organisations WHERE id=org FOR UPDATE;
            stamp:=clock_timestamp();
            IF host IS NULL OR NOT EXISTS(SELECT FROM public.login_sessions WHERE id=sid AND user_id=person
                    AND created_at>stamp-interval '5 minutes') THEN RETURN NULL; END IF;
            SELECT m.user_id INTO boss FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF action_name IN ('accept','preview') THEN
                SELECT * INTO invite FROM public.invitations WHERE fingerprint=proof AND organisation_id=org
                    AND email=mailbox AND state='sent' AND expires_at>clock_timestamp() FOR UPDATE;
                IF NOT FOUND OR invite.approver<>boss OR person IN (invite.issuer,boss)
                    OR (invite.role<>'employee' AND NOT strong)
                    OR EXISTS(SELECT FROM public.memberships WHERE organisation_id=org AND user_id=person)
                    OR EXISTS(SELECT FROM public.recovery_cases WHERE user_id=person AND state NOT IN ('complete','cancelled'))
                    THEN RETURN NULL; END IF;
                PERFORM 1 FROM public.memberships m JOIN public.users u ON m.user_id=u.id
                    WHERE m.organisation_id=org AND m.user_id=invite.issuer AND (
                        (invite.role='employee' AND m.role IN ('root_owner','hr')) OR
                        (invite.role<>'employee' AND m.role='admin' AND m.security_reviewer))
                    AND NOT m.suspended AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                IF NOT FOUND THEN RETURN NULL; END IF;
                PERFORM 1 FROM public.positions WHERE organisation_id=org AND id=invite.position_id AND active FOR SHARE;
                IF NOT FOUND THEN RETURN NULL; END IF;
                IF invite.manager_id IS NOT NULL THEN
                    PERFORM 1 FROM public.memberships m JOIN public.users u ON m.user_id=u.id
                      WHERE m.organisation_id=org AND m.id=invite.manager_id AND m.role='manager'
                      AND NOT m.suspended AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                    IF NOT FOUND THEN RETURN NULL; END IF;
                END IF;
                IF action_name='preview' THEN
                    RETURN (SELECT jsonb_build_object('company',company,'domain',host,'display_name',invite.display_name,
                        'department',department,'title',title,'role',invite.role) FROM public.positions WHERE id=invite.position_id);
                END IF;
                emp:='E-'||left(replace(gen_random_uuid()::text,'-',''),16);
                INSERT INTO public.memberships(organisation_id,user_id,role,security_reviewer,display_name,manager_id,position_id,employee_number)
                VALUES(org,person,CASE WHEN invite.role='security' THEN 'admin' ELSE invite.role END,
                    invite.role='security',invite.display_name,invite.manager_id,invite.position_id,emp);
                UPDATE public.invitations SET state='accepted',fingerprint=NULL WHERE id=invite.id;
                DELETE FROM public.login_sessions WHERE user_id=person AND id<>sid;
                DELETE FROM public.passkey_challenges WHERE user_id=person;
                INSERT INTO public.company_events(actor,organisation_id,action,allowed,invitation_id) VALUES(person,org,'invite_accepted',true,invite.id);
                RETURN jsonb_build_object('organisation_id',org,'company',company,'role',invite.role,'employee_number',emp);
            END IF;
            SELECT CASE WHEN role='admin' THEN 'security' ELSE role END INTO staff FROM public.memberships WHERE organisation_id=org AND user_id=person
                AND NOT suspended AND (role IN ('hr','root_owner') OR (role='admin' AND security_reviewer)) FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF action_name='list' THEN
                RETURN jsonb_build_object('role',staff,'domain',host,'positions',COALESCE((
                    SELECT jsonb_agg(jsonb_build_object('id',id,'department',department,'title',title) ORDER BY department,title)
                    FROM public.positions WHERE organisation_id=org AND active),'[]'::jsonb),
                    'pending',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',i.id,'email',i.email,
                        'display_name',i.display_name,'role',i.role,'position_id',i.position_id,'manager_id',i.manager_id,
                        'proposed_by',(SELECT display_name FROM public.memberships WHERE organisation_id=org AND user_id=i.issuer),
                        'issuer',i.issuer,'state',i.state,'expires_at',i.expires_at) ORDER BY i.expires_at)
                    FROM public.invitations i WHERE i.organisation_id=org AND i.state IN ('requested','sent')
                    AND i.expires_at>stamp AND (staff='root_owner' OR i.issuer=person)),'[]'::jsonb));
            ELSIF action_name='position' AND staff='root_owner' THEN
                INSERT INTO public.positions(organisation_id,department,title) VALUES(org,dept,job)
                    ON CONFLICT(organisation_id,department,title) DO UPDATE SET active=true RETURNING id INTO item;
            ELSIF action_name='archive' AND staff='root_owner' THEN
                UPDATE public.positions SET active=false WHERE organisation_id=org AND id=item AND active;
                IF NOT FOUND THEN RETURN NULL; END IF;
                UPDATE public.invitations SET state='cancelled',fingerprint=NULL WHERE organisation_id=org
                    AND position_id=item AND state IN ('requested','sent');
            ELSIF action_name='invite' THEN
                IF address=mailbox OR ((staff='security') IS DISTINCT FROM (requested_role<>'employee')) OR NOT EXISTS(
                    SELECT FROM public.positions WHERE organisation_id=org AND id=item AND active)
                    OR NOT public.take_verification_slot(sha256(convert_to('invite:'||org::text,'UTF8')),30,interval '1 hour')
                    THEN RETURN NULL; END IF;
                IF manager IS NOT NULL AND NOT EXISTS(SELECT FROM public.memberships WHERE organisation_id=org
                    AND id=manager AND role='manager' AND NOT suspended) THEN RETURN NULL; END IF;
                UPDATE public.invitations SET state='cancelled',fingerprint=NULL WHERE organisation_id=org
                    AND email=address AND state IN ('requested','sent') AND expires_at<=stamp;
                INSERT INTO public.invitations(organisation_id,issuer,email,display_name,position_id,manager_id,role,state,expires_at)
                    VALUES(org,person,address,label,item,manager,requested_role,'requested',stamp+interval '48 hours')
                    ON CONFLICT DO NOTHING RETURNING id INTO item;
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF action_name='cancel' THEN
                UPDATE public.invitations SET state='cancelled',fingerprint=NULL WHERE id=item AND organisation_id=org
                    AND (staff='root_owner' OR issuer=person) AND state IN ('requested','sent');
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF action_name='approve' AND staff='root_owner' THEN
                UPDATE public.invitations SET state='sent',approver=person,fingerprint=proof,expires_at=stamp+interval '24 hours'
                    WHERE id=item AND organisation_id=org AND state='requested' AND expires_at>stamp
                    AND email<>mailbox AND (role='employee' OR (issuer<>person AND EXISTS(
                        SELECT FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                        WHERE m.organisation_id=org AND m.user_id=invitations.issuer
                        AND m.role='admin' AND m.security_reviewer AND NOT m.suspended
                        AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u)))
                    RETURNING * INTO invite;
                IF NOT FOUND THEN RETURN NULL; END IF;
                result:=jsonb_build_object('send_to',invite.email,'name',company,'domain',host,'role',invite.role);
            ELSE RETURN NULL; END IF;
            INSERT INTO public.company_events(actor,organisation_id,action,allowed,invitation_id)
                VALUES(person,org,action_name,true,CASE WHEN action_name IN ('invite','approve','cancel') THEN item END);
            RETURN coalesce(result,jsonb_build_object('id',item));
        END $$
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Restoring owner self-approval is unsafe. Use a reviewed forward migration."
    )
