"""Local, supervised single-company employee recovery."""

from alembic import op

revision = "0013_assisted_recovery"
down_revision = "0012_company_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE public.memberships ADD security_reviewer boolean NOT NULL DEFAULT false"
    )
    op.execute("""
        CREATE TABLE public.recovery_cases (
            id uuid PRIMARY KEY, organisation_id uuid NOT NULL, member_id uuid NOT NULL,
            user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
            hr uuid NOT NULL, reviewer uuid,
            CHECK (hr<>user_id AND reviewer<>user_id AND hr<>reviewer),
            state varchar(16) NOT NULL CHECK(state IN
              ('requested','rechecking','waiting','released','enrolling','disputed','cancelled','complete')),
            deadline timestamptz NOT NULL, ready_at timestamptz,
            token_hash bytea, first_id bytea, first_key bytea, first_counter bigint,
            CHECK (state NOT IN ('waiting','released','enrolling') OR
                   (reviewer IS NOT NULL AND ready_at IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_open_recovery ON public.recovery_cases(user_id)
        WHERE state IN ('requested','rechecking','waiting','released','enrolling')
    """)
    op.execute("""
        CREATE TABLE public.recovery_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), case_id uuid NOT NULL,
            actor uuid NOT NULL, action varchar(24) NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        REVOKE ALL ON public.recovery_cases,public.recovery_events
        FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("ALTER TABLE public.recovery_cases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.recovery_events ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY cases ON public.recovery_cases TO easehr_mfa USING(true)")
    op.execute("GRANT SELECT,INSERT,UPDATE ON public.recovery_cases TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.recovery_event(cid uuid, actor_id uuid, event text)
        RETURNS void LANGUAGE sql SECURITY DEFINER STRICT SET search_path=pg_catalog,pg_temp AS $$
            INSERT INTO public.recovery_events(case_id,actor,action) VALUES(cid,actor_id,event)
        $$
    """)
    # The user row lock conflicts with FK checks when adding another membership.
    op.execute("""
        CREATE FUNCTION public.recovery_scope(org uuid, member uuid, h uuid, r uuid)
        RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE target uuid; matched integer;
        BEGIN
            SELECT m.user_id INTO target FROM public.memberships m
            WHERE m.organisation_id=org AND m.id=member AND m.role='employee' AND NOT m.suspended
            FOR SHARE;
            IF target IS NULL OR target=h OR target=r OR h=r THEN RETURN NULL; END IF;
            PERFORM 1 FROM public.users WHERE id=target AND disabled_at IS NULL
                AND email_verified_at IS NOT NULL FOR UPDATE;
            IF NOT FOUND OR EXISTS (SELECT FROM public.memberships
                WHERE user_id=target AND organisation_id<>org) THEN RETURN NULL; END IF;
            PERFORM 1 FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND NOT m.suspended AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND (m.role='root_owner'
                OR (m.role='hr' AND m.user_id=h)
                OR (m.role='admin' AND m.security_reviewer AND m.user_id=r))
                FOR SHARE OF m,u;
            GET DIAGNOSTICS matched = ROW_COUNT;
            IF matched <> (CASE WHEN r IS NULL THEN 2 ELSE 3 END)
            THEN RETURN NULL; END IF;
            RETURN target;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.recovery_scope(uuid,uuid,uuid,uuid), public.recovery_event(uuid,uuid,text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.recovery_scope(uuid,uuid,uuid,uuid), public.recovery_event(uuid,uuid,text) TO easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.stop_recovery() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE uid uuid; org uuid;
        BEGIN
            IF TG_TABLE_NAME='users' THEN uid:=OLD.id; ELSE uid:=OLD.user_id; END IF;
            IF TG_TABLE_NAME='memberships' THEN org:=OLD.organisation_id; END IF;
            WITH stopped AS (
                UPDATE public.recovery_cases SET state=CASE WHEN state='requested'
                    THEN 'cancelled' ELSE 'disputed' END,token_hash=NULL,
                    first_id=NULL,first_key=NULL,first_counter=NULL
                WHERE state IN ('requested','rechecking','waiting','released','enrolling')
                AND (org IS NULL OR organisation_id=org)
                AND (uid IN (hr,reviewer) OR (TG_TABLE_NAME<>'passkeys' AND user_id=uid))
                RETURNING id
            ) INSERT INTO public.recovery_events(case_id,actor,action)
                SELECT id,uid,'identity_changed' FROM stopped;
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.stop_recovery() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER stop_recovery AFTER UPDATE OF email,email_verified_at,disabled_at ON public.users FOR EACH ROW EXECUTE FUNCTION public.stop_recovery()"
    )
    op.execute(
        "CREATE TRIGGER stop_recovery AFTER UPDATE OR DELETE ON public.password_credentials FOR EACH ROW EXECUTE FUNCTION public.stop_recovery()"
    )
    op.execute(
        "CREATE TRIGGER stop_recovery AFTER DELETE ON public.passkeys FOR EACH ROW EXECUTE FUNCTION public.stop_recovery()"
    )
    op.execute(
        "CREATE TRIGGER stop_recovery AFTER UPDATE OR DELETE ON public.memberships FOR EACH ROW EXECUTE FUNCTION public.stop_recovery()"
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN IF EXISTS(SELECT FROM public.recovery_events) THEN
            RAISE EXCEPTION 'Cannot discard recovery records';
        END IF; END $$
    """)
    op.execute("DROP TRIGGER stop_recovery ON public.passkeys")
    op.execute("DROP TRIGGER stop_recovery ON public.users")
    op.execute("DROP TRIGGER stop_recovery ON public.password_credentials")
    op.execute("DROP TRIGGER stop_recovery ON public.memberships")
    op.execute(
        "DROP FUNCTION public.stop_recovery(),public.recovery_scope(uuid,uuid,uuid,uuid),public.recovery_event(uuid,uuid,text)"
    )
    op.execute("DROP TABLE public.recovery_events,public.recovery_cases")
    op.execute("ALTER TABLE public.memberships DROP COLUMN security_reviewer")
