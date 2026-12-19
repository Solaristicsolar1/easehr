"""Local account, organisation and invitation onboarding."""

from alembic import op

revision = "0016_onboarding"
down_revision = "0015_security_monitoring"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.signups(
            id uuid PRIMARY KEY, email varchar(254) NOT NULL CONSTRAINT uq_signups_email UNIQUE,
            fingerprint bytea NOT NULL CONSTRAINT uq_signups_fingerprint UNIQUE CHECK(octet_length(fingerprint)=32),
            expires_at timestamptz NOT NULL, challenge uuid, seed bytea,
            attempts integer NOT NULL DEFAULT 0)
    """)
    op.execute("""
        CREATE TABLE public.company_requests(
            applicant uuid PRIMARY KEY, domain varchar(253) NOT NULL,
            name varchar(150) NOT NULL, display_name varchar(100) NOT NULL,
            fingerprint bytea NOT NULL CONSTRAINT uq_company_requests_fingerprint UNIQUE, expires_at timestamptz NOT NULL)
    """)
    op.execute("""
        ALTER TABLE public.organisations ADD domain varchar(253)
            CONSTRAINT uq_organisations_domain UNIQUE
    """)
    op.execute("""
        CREATE TABLE public.positions(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            department varchar(80) NOT NULL, title varchar(100) NOT NULL,
            active boolean NOT NULL DEFAULT true,
            CONSTRAINT uq_positions_organisation_id_id UNIQUE(organisation_id,id),
            CONSTRAINT uq_positions_organisation_id_department_title UNIQUE(organisation_id,department,title))
    """)
    op.execute("""
        ALTER TABLE public.memberships ADD employee_number varchar(18),
            ADD position_id uuid,
            ADD CONSTRAINT uq_memberships_organisation_id_employee_number UNIQUE(organisation_id,employee_number),
            ADD FOREIGN KEY(organisation_id,position_id) REFERENCES public.positions(organisation_id,id)
    """)
    op.execute("""
        CREATE TABLE public.invitations(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organisation_id uuid NOT NULL,
            issuer uuid NOT NULL, approver uuid, email varchar(254) NOT NULL,
            display_name varchar(100) NOT NULL, position_id uuid NOT NULL,
            manager_id uuid, role varchar(16) NOT NULL CHECK(role IN ('employee','manager','hr','admin','security')),
            state varchar(16) NOT NULL CHECK(state IN ('requested','sent','cancelled','accepted')),
            expires_at timestamptz NOT NULL, fingerprint bytea CONSTRAINT uq_invitations_fingerprint UNIQUE,
            FOREIGN KEY(organisation_id,position_id) REFERENCES public.positions(organisation_id,id),
            CHECK((state='sent')=(fingerprint IS NOT NULL)),
            CHECK(state<>'sent' OR (approver IS NOT NULL AND octet_length(fingerprint)=32)))
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_pending_invitation ON public.invitations(organisation_id,email)
            WHERE state IN ('requested','sent')
    """)
    op.execute("""
        REVOKE ALL ON public.signups,public.company_requests,public.positions,public.invitations
        FROM PUBLIC,easehr_mfa,easehr_runtime,easehr_mailer
    """)
    op.execute("ALTER TABLE public.signups ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.company_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.positions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.invitations ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY pending_signup ON public.signups TO easehr_mfa USING(true)"
    )
    op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON public.signups TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.signup_allowed(address text) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.take_verification_slot(sha256(convert_to('signup:'||address,'UTF8')),1,interval '1 minute')
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.finish_signup(candidate uuid, proof bytea, encoded text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
        DECLARE address text;
        BEGIN
            DELETE FROM public.signups WHERE id=candidate AND fingerprint=proof
              AND challenge IS NOT NULL AND attempts<5 AND expires_at>clock_timestamp()
              RETURNING email INTO address;
            IF NOT FOUND THEN RETURN false; END IF;
            INSERT INTO public.users(id,email,email_verified_at) VALUES(candidate,address,statement_timestamp())
                ON CONFLICT DO NOTHING;
            IF NOT FOUND THEN RETURN false; END IF;
            INSERT INTO public.password_credentials(user_id,password_hash) VALUES(candidate,encoded);
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.onboard(sid uuid, action_name text, org uuid, item uuid,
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
            IF NOT FOUND OR host IS NULL THEN RETURN NULL; END IF;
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
                    WHERE m.organisation_id=org AND m.user_id=invite.issuer AND m.role IN ('root_owner','hr')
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
                INSERT INTO public.company_events(actor,organisation_id,action,allowed) VALUES(person,org,'invite_accepted',true);
                RETURN jsonb_build_object('organisation_id',org,'company',company,'role',invite.role,'employee_number',emp);
            END IF;
            SELECT role INTO staff FROM public.memberships WHERE organisation_id=org AND user_id=person
                AND NOT suspended AND role IN ('hr','root_owner') FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF action_name='list' THEN
                RETURN jsonb_build_object('role',staff,'domain',host,'positions',COALESCE((
                    SELECT jsonb_agg(jsonb_build_object('id',id,'department',department,'title',title) ORDER BY department,title)
                    FROM public.positions WHERE organisation_id=org AND active),'[]'::jsonb),
                    'pending',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',i.id,'email',i.email,
                        'display_name',i.display_name,'role',i.role,'position_id',i.position_id,'manager_id',i.manager_id,
                        'state',i.state,'expires_at',i.expires_at) ORDER BY i.expires_at)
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
                IF address=mailbox OR (staff='hr' AND requested_role<>'employee') OR NOT EXISTS(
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
                    AND email<>mailbox RETURNING * INTO invite;
                IF NOT FOUND THEN RETURN NULL; END IF;
                result:=jsonb_build_object('send_to',invite.email,'name',company,'domain',host,'role',invite.role);
            ELSE RETURN NULL; END IF;
            INSERT INTO public.company_events(actor,organisation_id,action,allowed) VALUES(person,org,action_name,true);
            RETURN coalesce(result,jsonb_build_object('id',item));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.invalidate_onboarding() RETURNS trigger LANGUAGE plpgsql
        SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE person uuid; company uuid; member uuid;
        BEGIN
            IF TG_TABLE_NAME='memberships' THEN
                person:=OLD.user_id; company:=OLD.organisation_id; member:=OLD.id;
            ELSE
                IF TG_TABLE_NAME='users' THEN person:=OLD.id; ELSE person:=OLD.user_id; END IF;
                DELETE FROM public.company_requests WHERE applicant=person;
            END IF;
            UPDATE public.invitations SET state='cancelled',fingerprint=NULL
                WHERE (company IS NULL OR organisation_id=company) AND (person IN (issuer,approver) OR manager_id=member)
                AND state IN ('requested','sent');
            RETURN NULL;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER stop_onboarding AFTER UPDATE OF role,suspended,user_id OR DELETE ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.invalidate_onboarding()"
    )
    op.execute(
        "CREATE TRIGGER stop_onboarding AFTER UPDATE OF email,email_verified_at,disabled_at ON public.users FOR EACH ROW EXECUTE FUNCTION public.invalidate_onboarding()"
    )
    op.execute(
        "CREATE TRIGGER stop_onboarding AFTER UPDATE OR DELETE ON public.password_credentials FOR EACH ROW EXECUTE FUNCTION public.invalidate_onboarding()"
    )
    op.execute(
        "CREATE TRIGGER stop_onboarding AFTER DELETE ON public.passkeys FOR EACH ROW EXECUTE FUNCTION public.invalidate_onboarding()"
    )
    op.execute("""
        REVOKE ALL ON FUNCTION public.onboard(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea),
            public.signup_allowed(text),public.finish_signup(uuid,bytea,text),public.invalidate_onboarding() FROM PUBLIC
    """)
    op.execute("""
        GRANT EXECUTE ON FUNCTION public.onboard(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea),
            public.signup_allowed(text),public.finish_signup(uuid,bytea,text) TO easehr_mfa
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN IF EXISTS(SELECT FROM public.organisations WHERE domain IS NOT NULL)
            OR EXISTS(SELECT FROM public.signups) OR EXISTS(SELECT FROM public.company_requests)
            THEN RAISE EXCEPTION 'Cannot discard onboarding records'; END IF; END $$
    """)
    op.execute("DROP TRIGGER stop_onboarding ON public.password_credentials")
    op.execute("DROP TRIGGER stop_onboarding ON public.passkeys")
    op.execute("DROP TRIGGER stop_onboarding ON public.users")
    op.execute("DROP TRIGGER stop_onboarding ON public.memberships")
    op.execute(
        "DROP FUNCTION public.onboard(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea),public.signup_allowed(text),public.finish_signup(uuid,bytea,text),public.invalidate_onboarding()"
    )
    op.execute("DROP TABLE public.invitations,public.company_requests,public.signups")
    op.execute(
        "ALTER TABLE public.memberships DROP COLUMN position_id,DROP COLUMN employee_number"
    )
    op.execute("DROP TABLE public.positions")
    op.execute("ALTER TABLE public.organisations DROP COLUMN domain")
