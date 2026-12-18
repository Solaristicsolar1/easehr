"""Explicit, company-scoped ownership succession."""

from alembic import op

revision = "0014_ownership"
down_revision = "0013_assisted_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.ownership_plans(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL, incumbent uuid NOT NULL, successor uuid NOT NULL,
            hr uuid, reviewer uuid, state varchar(16) NOT NULL,
            ready_at timestamptz NOT NULL, expires_at timestamptz NOT NULL,
            CHECK (state IN ('planned','standby','review','holding','cancelled','expired','complete')),
            CHECK (incumbent<>successor AND ((hr IS NULL AND reviewer IS NULL)
                OR (hr IS NOT NULL AND reviewer IS NOT NULL AND hr<>reviewer
                    AND hr NOT IN (incumbent,successor) AND reviewer NOT IN (incumbent,successor))))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_ownership_plan ON public.ownership_plans(organisation_id)
        WHERE state IN ('planned','standby','review','holding')
    """)
    op.execute("""
        CREATE TABLE public.ownership_events(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organisation_id uuid NOT NULL,
            plan_id uuid, actor uuid NOT NULL, subject uuid NOT NULL,
            action varchar(24) NOT NULL, occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        REVOKE ALL ON public.ownership_events,public.ownership_plans
        FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("ALTER TABLE public.ownership_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.ownership_plans ENABLE ROW LEVEL SECURITY")
    # Invalidated approvals must not become usable again after a role is restored.
    op.execute("""
        CREATE FUNCTION public.invalidate_ownership() RETURNS trigger LANGUAGE plpgsql
        SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE person uuid; company uuid;
        BEGIN
            IF TG_TABLE_NAME='users' THEN person:=OLD.id; ELSE person:=OLD.user_id; END IF;
            IF TG_TABLE_NAME='memberships' THEN company:=OLD.organisation_id; END IF;
            WITH stopped AS (
                UPDATE public.ownership_plans SET state='cancelled'
                WHERE state IN ('planned','standby','review','holding')
                    AND (company IS NULL OR organisation_id=company)
                    AND person IN (incumbent,successor,hr,reviewer)
                RETURNING organisation_id,id,successor
            )
            INSERT INTO public.ownership_events(organisation_id,plan_id,actor,subject,action)
                SELECT organisation_id,id,person,successor,'eligibility_changed' FROM stopped;
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.invalidate_ownership() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER invalidate_ownership AFTER UPDATE OF role,user_id,organisation_id,id,suspended,security_reviewer
        OR DELETE ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.invalidate_ownership()
    """)
    op.execute("""
        CREATE TRIGGER invalidate_ownership AFTER UPDATE OF email,email_verified_at,disabled_at
        ON public.users FOR EACH ROW EXECUTE FUNCTION public.invalidate_ownership()
    """)
    op.execute("""
        CREATE TRIGGER invalidate_ownership AFTER UPDATE OR DELETE ON public.password_credentials
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_ownership()
    """)
    op.execute("""
        CREATE TRIGGER invalidate_ownership AFTER DELETE ON public.passkeys
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_ownership()
    """)
    op.execute("""
        CREATE FUNCTION public.ownership_step(sid uuid, org uuid, step text, pid uuid,
            nominee uuid, witness uuid, officer uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            p public.ownership_plans%ROWTYPE;
            person uuid; boss uuid; candidate uuid; human uuid; guard uuid;
            stamp timestamptz; recipients text[]; expected integer; actual integer;
        BEGIN
            PERFORM 1 FROM public.organisations WHERE id=org FOR UPDATE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            SELECT s.user_id INTO person FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND s.bound_pair AND s.method='passkey'
                AND s.created_at>stamp-interval '5 minutes' AND s.last_seen>stamp-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF s,u;
            IF person IS NULL THEN RETURN NULL; END IF;
            SELECT user_id INTO boss FROM public.memberships
                WHERE organisation_id=org AND role='root_owner' AND NOT suspended FOR UPDATE;
            IF boss IS NULL THEN RETURN NULL; END IF;
            SELECT * INTO p FROM public.ownership_plans WHERE organisation_id=org
                AND state IN ('planned','standby','review','holding') FOR UPDATE;
            IF p.id IS NOT NULL AND stamp>=p.expires_at THEN
                IF person<>boss OR step NOT IN ('plan','designate') THEN RETURN NULL; END IF;
                UPDATE public.ownership_plans SET state='expired' WHERE id=p.id;
                INSERT INTO public.ownership_events(organisation_id,plan_id,actor,subject,action)
                    VALUES(org,p.id,person,p.successor,'expired');
                p.id:=NULL;
            END IF;
            IF step IN ('plan','designate','suspend_admin') THEN
                IF person<>boss OR pid IS NOT NULL THEN RETURN NULL; END IF;
                SELECT user_id INTO candidate FROM public.memberships
                    WHERE organisation_id=org AND id=nominee AND role='admin' AND NOT suspended
                    AND (step='suspend_admin' OR NOT security_reviewer) FOR UPDATE;
                IF candidate IS NULL THEN RETURN NULL; END IF;
                IF step='suspend_admin' THEN
                    UPDATE public.memberships SET suspended=true,security_reviewer=false
                        WHERE organisation_id=org AND user_id=candidate;
                    INSERT INTO public.ownership_events(organisation_id,actor,subject,action)
                        VALUES(org,person,candidate,step);
                    RETURN jsonb_build_object('state','suspended','addresses',
                        ARRAY(SELECT email FROM public.users WHERE id IN (boss,candidate)));
                END IF;
                IF p.id IS NOT NULL THEN RETURN NULL; END IF;
                IF step='designate' THEN
                    SELECT user_id INTO human FROM public.memberships WHERE organisation_id=org
                        AND id=witness AND role='hr' AND NOT suspended FOR SHARE;
                    SELECT user_id INTO guard FROM public.memberships WHERE organisation_id=org
                        AND id=officer AND role='admin' AND security_reviewer AND NOT suspended FOR SHARE;
                    IF human IS NULL OR guard IS NULL THEN RETURN NULL; END IF;
                END IF;
                p.id:=gen_random_uuid(); p.incumbent:=boss; p.successor:=candidate;
                p.hr:=human; p.reviewer:=guard;
                p.state:=CASE WHEN step='plan' THEN 'planned' ELSE 'standby' END;
                p.ready_at:=stamp+CASE WHEN step='plan' THEN interval '24 hours' ELSE interval '168 hours' END;
                p.expires_at:=stamp+CASE WHEN step='plan' THEN interval '72 hours' ELSE interval '365 days' END;
            ELSIF p.id IS NULL OR p.id IS DISTINCT FROM pid OR p.incumbent<>boss THEN
                RETURN NULL;
            END IF;
            IF person NOT IN (boss,p.successor) AND person IS DISTINCT FROM p.hr
                AND person IS DISTINCT FROM p.reviewer THEN RETURN NULL; END IF;

            SELECT id INTO candidate FROM public.memberships WHERE organisation_id=org
                AND user_id=p.successor FOR SHARE;
            IF step<>'cancel' AND candidate IS DISTINCT FROM nominee THEN RETURN NULL; END IF;
            -- Lock each person's membership and verified alert address through commit.
            expected:=CASE WHEN p.hr IS NULL THEN 2 ELSE 4 END;
            PERFORM 1 FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND NOT m.suspended AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND (
                    (u.id=boss AND m.role='root_owner') OR
                    (u.id=p.successor AND m.role='admin' AND NOT m.security_reviewer) OR
                    (u.id=p.hr AND m.role='hr') OR
                    (u.id=p.reviewer AND m.role='admin' AND m.security_reviewer))
                FOR SHARE OF m,u;
            GET DIAGNOSTICS actual=ROW_COUNT;
            IF actual<>expected THEN RETURN NULL; END IF;
            SELECT array_agg(email::text) INTO recipients FROM public.users
                WHERE id IN (boss,p.successor,p.hr,p.reviewer);
            IF step IN ('plan','designate') THEN
                INSERT INTO public.ownership_plans(id,organisation_id,incumbent,successor,hr,reviewer,state,ready_at,expires_at)
                    VALUES(p.id,org,boss,p.successor,p.hr,p.reviewer,p.state,p.ready_at,p.expires_at);
            ELSIF step='cancel' THEN
                p.state:='cancelled';
            ELSIF step='verify_authority' AND person=p.hr AND p.state='standby' AND stamp>=p.ready_at THEN
                p.state:='review'; p.expires_at:=stamp+interval '24 hours';
            ELSIF step='confirm_independently' AND person=p.reviewer AND p.state='review' THEN
                p.state:='holding'; p.ready_at:=stamp+interval '72 hours'; p.expires_at:=stamp+interval '96 hours';
            ELSIF step='accept' AND person=p.successor AND p.state IN ('planned','holding')
                AND stamp>=p.ready_at THEN
                p.state:='complete';
            ELSE RETURN NULL;
            END IF;
            UPDATE public.ownership_plans SET state=p.state,ready_at=p.ready_at,expires_at=p.expires_at WHERE id=p.id;
            IF p.state='complete' THEN
                UPDATE public.memberships SET role='employee',suspended=true,security_reviewer=false
                    WHERE organisation_id=org AND user_id=boss AND role='root_owner';
                IF NOT FOUND THEN RAISE EXCEPTION 'Missing incumbent'; END IF;
                UPDATE public.memberships SET role='root_owner',manager_id=NULL,security_reviewer=false
                    WHERE organisation_id=org AND user_id=p.successor AND role='admin' AND NOT suspended;
                IF NOT FOUND THEN RAISE EXCEPTION 'Missing successor'; END IF;
                DELETE FROM public.login_sessions WHERE user_id IN (boss,p.successor);
                DELETE FROM public.passkey_challenges WHERE user_id IN (boss,p.successor);
            END IF;
            INSERT INTO public.ownership_events(organisation_id,plan_id,actor,subject,action)
                VALUES(org,p.id,person,p.successor,step);
            RETURN jsonb_build_object('nominee',candidate,'plan_id',p.id,'state',p.state,'ready_at',p.ready_at,
                'expires_at',p.expires_at,'addresses',recipients);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.ownership_step(uuid,uuid,text,uuid,uuid,uuid,uuid) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.ownership_step(uuid,uuid,text,uuid,uuid,uuid,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN IF EXISTS(SELECT FROM public.ownership_events) THEN
            RAISE EXCEPTION 'Cannot discard ownership history';
        END IF; END $$
    """)
    op.execute(
        "DROP FUNCTION public.ownership_step(uuid,uuid,text,uuid,uuid,uuid,uuid)"
    )
    op.execute("DROP TRIGGER invalidate_ownership ON public.memberships")
    op.execute("DROP TRIGGER invalidate_ownership ON public.users")
    op.execute("DROP TRIGGER invalidate_ownership ON public.password_credentials")
    op.execute("DROP TRIGGER invalidate_ownership ON public.passkeys")
    op.execute("DROP FUNCTION public.invalidate_ownership()")
    op.execute("DROP TABLE public.ownership_events,public.ownership_plans")
