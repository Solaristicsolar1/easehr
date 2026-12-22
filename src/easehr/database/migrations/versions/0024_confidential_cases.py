"""Private intake with a durable routing state and explicit recipient."""

from alembic import op

revision = "0024_confidential_cases"
down_revision = "0023_leave_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.confidential_cases(
            id uuid PRIMARY KEY, organisation_id uuid NOT NULL,
            reporter uuid NOT NULL, reviewer uuid NOT NULL CHECK(reviewer<>reporter),
            recipient uuid NOT NULL, urgent boolean NOT NULL,
            sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 29 AND 16028),
            state text NOT NULL DEFAULT 'queued' CHECK(state IN
                ('queued','held','review','priority','acknowledged')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            routed_at timestamptz, opened_at timestamptz, acknowledged_at timestamptz)
    """)
    op.execute("ALTER TABLE public.confidential_cases ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.confidential_cases FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE INDEX cases_pending ON public.confidential_cases(urgent DESC,created_at)
        WHERE state='queued'
    """)
    op.execute("""
        CREATE FUNCTION public.case_reviewers(org uuid) RETURNS TABLE(mid uuid,uid uuid,label text,kind text)
        LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT m.id,m.user_id,m.display_name::text,m.role::text
            FROM public.memberships m JOIN public.users u ON u.id=m.user_id
            WHERE m.organisation_id=org AND NOT m.suspended AND u.disabled_at IS NULL
            AND u.email_verified_at IS NOT NULL AND (m.role='hr' OR (m.role='admin' AND m.security_reviewer))
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.case_reviewers(uuid) FROM PUBLIC")
    op.execute("""
        CREATE FUNCTION public.private_case(sid uuid,org uuid,step text,ticket uuid,target uuid,
            priority boolean,payload bytea) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; member uuid; strong boolean; recipient_user uuid; result jsonb;
        BEGIN
            SELECT m.user_id,m.id,s.bound_pair INTO person,member,strong
            FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
            JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
            WHERE s.id=sid AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND NOT m.suspended AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
            FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step='options' THEN
                RETURN jsonb_build_object('reviewers',coalesce((SELECT jsonb_agg(jsonb_build_object(
                    'id',mid,'name',label,'role',kind) ORDER BY label,mid)
                    FROM public.case_reviewers(org) WHERE uid<>person),'[]'::jsonb),
                    'mine',coalesce((SELECT jsonb_agg(row_data ORDER BY created_at DESC) FROM
                    (SELECT created_at,jsonb_build_object('id',id,'state',state) row_data
                    FROM public.confidential_cases WHERE organisation_id=org AND reporter=person
                    ORDER BY created_at DESC LIMIT 50) recent),'[]'::jsonb));
            ELSIF step='submit' THEN
                SELECT uid INTO recipient_user FROM public.case_reviewers(org)
                    WHERE mid=target AND uid<>person;
                IF NOT FOUND OR ticket IS NULL OR priority IS NULL OR payload IS NULL
                    OR NOT public.take_verification_slot(sha256(convert_to('case:'||org::text||person::text,'UTF8')),20,interval '1 day')
                    THEN RETURN NULL; END IF;
                INSERT INTO public.confidential_cases(id,organisation_id,reporter,reviewer,recipient,urgent,sealed)
                VALUES(ticket,org,person,recipient_user,target,priority,payload)
                ON CONFLICT DO NOTHING;
                IF NOT FOUND THEN RETURN NULL; END IF;
                RETURN jsonb_build_object('id',ticket);
            END IF;
            IF NOT strong OR NOT EXISTS(SELECT FROM public.case_reviewers(org) WHERE uid=person AND mid=member)
                THEN RETURN NULL; END IF;
            IF step='inbox' THEN
                SELECT jsonb_build_object('cases',coalesce(jsonb_agg(row_data ORDER BY urgent DESC,created_at),'[]'::jsonb))
                INTO result FROM (SELECT urgent,created_at,jsonb_build_object('id',id,'state',state) row_data
                    FROM public.confidential_cases WHERE organisation_id=org AND reviewer=person
                    AND recipient=member AND state IN ('review','priority')
                    ORDER BY urgent DESC,created_at LIMIT 50) queue;
            ELSIF step='read' THEN
                UPDATE public.confidential_cases SET opened_at=coalesce(opened_at,clock_timestamp())
                    WHERE organisation_id=org AND id=ticket AND reviewer=person AND recipient=member
                    AND state IN ('review','priority')
                    RETURNING jsonb_build_object('sealed',encode(sealed,'base64'),'recipient',recipient) INTO result;
            ELSIF step='ack' THEN
                UPDATE public.confidential_cases SET state='acknowledged',acknowledged_at=clock_timestamp()
                    WHERE organisation_id=org AND id=ticket AND reviewer=person AND recipient=member
                    AND opened_at IS NOT NULL AND state IN ('review','priority') RETURNING jsonb_build_object('id',id) INTO result;
            END IF;
            RETURN result;
        END $$
    """)
    signature = "public.private_case(uuid,uuid,text,uuid,uuid,boolean,bytea)"
    op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")
    op.execute("""
        CREATE FUNCTION public.hold_private_cases() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.confidential_cases SET state='held',routed_at=clock_timestamp()
            WHERE organisation_id=OLD.organisation_id AND recipient=OLD.id AND reviewer=OLD.user_id
                AND state IN ('priority','review','queued');
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.hold_private_cases() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER hold_reassigned_cases AFTER UPDATE ON public.memberships
        FOR EACH ROW WHEN (NEW.suspended OR NEW.user_id<>OLD.user_id OR NEW.role<>OLD.role
            OR NEW.security_reviewer IS DISTINCT FROM OLD.security_reviewer)
        EXECUTE FUNCTION public.hold_private_cases()
    """)
    op.execute("""
        CREATE FUNCTION public.next_case() RETURNS TABLE(ticket uuid,urgent boolean,eligible boolean)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT c.id,c.urgent,EXISTS(SELECT FROM public.case_reviewers(c.organisation_id)
                WHERE mid=c.recipient AND uid=c.reviewer)
            FROM public.confidential_cases c WHERE c.state='queued'
            ORDER BY c.urgent DESC,c.created_at LIMIT 1 FOR UPDATE OF c SKIP LOCKED
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.route_case(ticket uuid,destination text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.confidential_cases c SET state=destination,routed_at=clock_timestamp()
            WHERE c.id=ticket AND c.state='queued' AND destination=CASE
                WHEN NOT EXISTS(SELECT FROM public.case_reviewers(c.organisation_id)
                    WHERE mid=c.recipient AND uid=c.reviewer) THEN 'held'
                WHEN c.urgent THEN 'priority' ELSE 'review' END;
            RETURN FOUND;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.next_case(),public.route_case(uuid,text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.next_case(),public.route_case(uuid,text) TO easehr_runtime"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Preserve confidential reports with a reviewed forward migration."
    )
