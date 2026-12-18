"""Scoped security alerts, append-only incident transitions and local delivery."""

from alembic import op

revision = "0015_security_monitoring"
down_revision = "0014_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.security_log (
            seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            incident_id uuid NOT NULL, organisation_id uuid, subject uuid NOT NULL,
            initiator uuid, reference uuid, kind varchar(48) NOT NULL,
            phase varchar(16) NOT NULL CHECK (phase IN ('open','acknowledged','escalated','resolved')),
            responder uuid, occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_security_log_incident_id_phase UNIQUE(incident_id,phase)
        )
    """)
    op.execute(
        "CREATE INDEX ix_security_log_organisation_id_seq ON public.security_log(organisation_id,seq)"
    )
    op.execute(
        "CREATE INDEX ix_security_log_subject_seq ON public.security_log(subject,seq)"
    )
    op.execute(
        "CREATE INDEX ix_mfa_events_user_id_occurred_at ON public.mfa_events(user_id,occurred_at)"
    )
    op.execute("""
        CREATE TABLE public.security_notices (
            entry bigint NOT NULL REFERENCES public.security_log(seq),
            recipient uuid NOT NULL, attempts integer NOT NULL DEFAULT 0,
            available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(entry,recipient)
        )
    """)
    op.execute("""
        REVOKE ALL ON public.security_log,public.security_notices
        FROM PUBLIC,easehr_mfa,easehr_runtime,easehr_mailer
    """)
    op.execute("ALTER TABLE public.security_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.security_notices ENABLE ROW LEVEL SECURITY")
    op.execute("""
        CREATE FUNCTION public.keep_security_log() RETURNS trigger LANGUAGE plpgsql
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN RAISE EXCEPTION 'Security history is append-only'; END $$
    """)
    op.execute("""
        CREATE TRIGGER keep_security_log BEFORE UPDATE OR DELETE OR TRUNCATE
        ON public.security_log FOR EACH STATEMENT EXECUTE FUNCTION public.keep_security_log()
    """)
    op.execute("""
        CREATE FUNCTION public.detect_security_event() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE company uuid; person uuid; actor uuid; ref uuid; reason text; failures integer;
        BEGIN
            IF TG_TABLE_NAME='mfa_events' THEN
                person:=NEW.user_id;
                IF NEW.action='ownership_denied' THEN
                    reason:='ownership_denied';
                ELSIF NEW.action IN ('denied','passkey_denied','login_denied','login_totp','login_passkey') THEN
                    SELECT count(*) INTO failures FROM public.mfa_events
                    WHERE user_id=person AND action IN ('denied','passkey_denied','login_denied')
                        AND occurred_at>=clock_timestamp()-interval '5 minutes';
                    IF failures<3 THEN RETURN NULL; END IF;
                    reason:=CASE WHEN NEW.action IN ('login_totp','login_passkey')
                        THEN 'login_after_failures' ELSE 'repeated_failures' END;
                ELSE RETURN NULL;
                END IF;
            ELSIF TG_TABLE_NAME='login_sessions' THEN
                person:=NEW.user_id;
                IF NOT EXISTS (SELECT FROM public.login_sessions WHERE user_id=person AND id<>NEW.id
                    AND browser<>NEW.browser AND last_seen>clock_timestamp()-interval '15 minutes'
                    AND created_at>clock_timestamp()-interval '8 hours') THEN RETURN NULL; END IF;
                reason:='different_browser';
            ELSIF TG_TABLE_NAME='recovery_events' THEN
                IF NEW.action NOT IN ('in_person','claim_denied','disputed','identity_changed','complete')
                    THEN RETURN NULL; END IF;
                SELECT organisation_id,user_id INTO company,person FROM public.recovery_cases WHERE id=NEW.case_id;
                IF company IS NULL THEN RETURN NULL; END IF;
                ref:=NEW.case_id; actor:=NEW.actor; reason:='recovery_'||NEW.action;
            ELSIF TG_TABLE_NAME='ownership_events' THEN
                company:=NEW.organisation_id; person:=NEW.subject; actor:=NEW.actor;
                ref:=NEW.plan_id; reason:='ownership_'||NEW.action;
            ELSE RETURN NULL;
            END IF;
            IF (company IS NULL OR reason='recovery_claim_denied') AND EXISTS (
                SELECT FROM public.security_log WHERE subject=person AND kind=reason AND phase='open'
                AND organisation_id IS NOT DISTINCT FROM company AND reference IS NOT DISTINCT FROM ref
                AND occurred_at>clock_timestamp()-interval '5 minutes'
            ) THEN RETURN NULL; END IF;
            INSERT INTO public.security_log(incident_id,organisation_id,subject,initiator,reference,kind,phase)
            VALUES(gen_random_uuid(),company,person,actor,ref,reason,'open');
            RETURN NULL;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER detect_mfa AFTER INSERT ON public.mfa_events FOR EACH ROW EXECUTE FUNCTION public.detect_security_event()"
    )
    op.execute(
        "CREATE TRIGGER detect_session AFTER INSERT ON public.login_sessions FOR EACH ROW EXECUTE FUNCTION public.detect_security_event()"
    )
    op.execute(
        "CREATE TRIGGER detect_recovery AFTER INSERT ON public.recovery_events FOR EACH ROW EXECUTE FUNCTION public.detect_security_event()"
    )
    op.execute(
        "CREATE TRIGGER detect_owner AFTER INSERT ON public.ownership_events FOR EACH ROW EXECUTE FUNCTION public.detect_security_event()"
    )
    op.execute("""
        CREATE FUNCTION public.queue_security_notice() RETURNS trigger LANGUAGE plpgsql
        SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF NEW.phase NOT IN ('open','escalated') THEN RETURN NULL; END IF;
            IF NEW.organisation_id IS NULL THEN
                INSERT INTO public.security_notices(entry,recipient) VALUES(NEW.seq,NEW.subject);
            ELSE
                INSERT INTO public.security_notices(entry,recipient)
                SELECT NEW.seq,m.user_id FROM public.memberships m WHERE m.organisation_id=NEW.organisation_id
                    AND NOT m.suspended AND (m.role='root_owner' OR (m.role='admin' AND m.security_reviewer));
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER queue_notice AFTER INSERT ON public.security_log FOR EACH ROW EXECUTE FUNCTION public.queue_security_notice()"
    )
    op.execute("""
        CREATE FUNCTION public.security_review(sid uuid, org uuid, ticket uuid, decision text, before_seq bigint)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE person uuid; strong boolean; fresh boolean; item public.security_log%ROWTYPE; answer jsonb;
        BEGIN
            SELECT s.user_id,s.bound_pair,s.created_at>clock_timestamp()-interval '5 minutes'
                INTO person,strong,fresh FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND s.created_at>clock_timestamp()-interval '8 hours' FOR SHARE OF u,s;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF org IS NOT NULL THEN
                IF NOT strong THEN RETURN NULL; END IF;
                PERFORM 1 FROM public.memberships m
                JOIN public.memberships b ON b.organisation_id=m.organisation_id AND b.role='root_owner'
                JOIN public.users u ON u.id=b.user_id
                WHERE m.organisation_id=org AND m.user_id=person AND NOT m.suspended AND NOT b.suspended
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                    AND (m.role='root_owner' OR (m.role='admin' AND m.security_reviewer))
                    FOR SHARE OF m,b,u;
                IF NOT FOUND THEN RETURN NULL; END IF;
            END IF;
            IF decision='list' THEN
                SELECT jsonb_agg(to_jsonb(x) ORDER BY x.seq DESC) INTO answer FROM (
                    SELECT l.seq,l.incident_id,l.kind,l.phase,l.occurred_at,l.reference,
                        (SELECT jsonb_agg(jsonb_build_object('phase',a.phase,'at',a.occurred_at)
                            ORDER BY a.seq) FROM public.security_log a
                            WHERE a.incident_id=l.incident_id) AS history,
                        (org IS NOT NULL AND person<>l.subject AND person IS DISTINCT FROM l.initiator) AS independent
                    FROM public.security_log l WHERE
                    ((org IS NULL AND l.organisation_id IS NULL AND l.subject=person) OR l.organisation_id=org)
                    AND (before_seq IS NULL OR l.seq<before_seq)
                    AND NOT EXISTS (SELECT FROM public.security_log n WHERE n.incident_id=l.incident_id AND n.seq>l.seq)
                    ORDER BY l.seq DESC LIMIT 50
                ) x;
                RETURN jsonb_build_object('incidents',coalesce(answer,'[]'::jsonb));
            END IF;
            IF ticket IS NULL OR org IS NULL OR NOT fresh OR decision IS NULL THEN RETURN NULL; END IF;
            PERFORM 1 FROM public.security_log WHERE incident_id=ticket AND organisation_id=org AND phase='open' FOR UPDATE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO item FROM public.security_log WHERE incident_id=ticket AND organisation_id=org ORDER BY seq DESC LIMIT 1;
            IF NOT ((decision='acknowledged' AND item.phase='open')
                OR (decision='escalated' AND item.phase IN ('open','acknowledged'))
                OR (decision='resolved' AND item.phase IN ('acknowledged','escalated')
                    AND person<>item.subject AND person IS DISTINCT FROM item.initiator))
                THEN RETURN NULL; END IF;
            INSERT INTO public.security_log(incident_id,organisation_id,subject,initiator,reference,kind,phase,responder)
            VALUES(ticket,org,item.subject,item.initiator,item.reference,item.kind,decision,person);
            RETURN jsonb_build_object('phase',decision);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.next_security_notice() RETURNS TABLE(entry_id bigint,recipient_id uuid,
            address text,reason text,stage text)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE job public.security_notices%ROWTYPE;
        BEGIN
            SELECT * INTO job FROM public.security_notices n WHERE n.available_at<=clock_timestamp()
                AND n.attempts<6 ORDER BY n.available_at,n.entry LIMIT 1 FOR UPDATE SKIP LOCKED;
            IF NOT FOUND THEN RETURN; END IF;
            UPDATE public.security_notices n SET attempts=n.attempts+1,
                available_at=clock_timestamp()+interval '30 seconds'*power(2,n.attempts)
                WHERE n.entry=job.entry AND n.recipient=job.recipient;
            RETURN QUERY SELECT job.entry,job.recipient,u.email::text,l.kind::text,l.phase::text
                FROM public.security_log l JOIN public.users u ON u.id=job.recipient
                WHERE l.seq=job.entry AND u.disabled_at IS NULL AND u.email_verified_at<=l.occurred_at
                AND (u.id=l.subject AND l.organisation_id IS NULL OR EXISTS(
                    SELECT FROM public.memberships m WHERE m.organisation_id=l.organisation_id
                    AND m.user_id=u.id AND NOT m.suspended
                    AND (m.role='root_owner' OR (m.role='admin' AND m.security_reviewer))));
            IF NOT FOUND THEN
                DELETE FROM public.security_notices WHERE entry=job.entry AND recipient=job.recipient;
            END IF;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.sent_security_notice(e bigint, r uuid) RETURNS void LANGUAGE sql
        SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            DELETE FROM public.security_notices WHERE entry=e AND recipient=r
        $$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION public.keep_security_log(), public.detect_security_event(),
            public.queue_security_notice(), public.security_review(uuid,uuid,uuid,text,bigint),
            public.next_security_notice(),public.sent_security_notice(bigint,uuid) FROM PUBLIC
    """)
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.security_review(uuid,uuid,uuid,text,bigint) TO easehr_mfa"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.next_security_notice(), public.sent_security_notice(bigint,uuid) TO easehr_mailer"
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN IF EXISTS(SELECT FROM public.security_log) THEN
            RAISE EXCEPTION 'Cannot discard security history';
        END IF; END $$
    """)
    op.execute("DROP TRIGGER detect_mfa ON public.mfa_events")
    op.execute("DROP TRIGGER detect_session ON public.login_sessions")
    op.execute("DROP TRIGGER detect_recovery ON public.recovery_events")
    op.execute("DROP TRIGGER detect_owner ON public.ownership_events")
    op.execute("DROP TABLE public.security_notices,public.security_log")
    op.execute("DROP INDEX public.ix_mfa_events_user_id_occurred_at")
    op.execute("""
        DROP FUNCTION public.keep_security_log(),public.detect_security_event(),public.queue_security_notice(),
            public.security_review(uuid,uuid,uuid,text,bigint),public.next_security_notice(),public.sent_security_notice(bigint,uuid)
    """)
