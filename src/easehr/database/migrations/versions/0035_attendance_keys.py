"""Bind company attendance approval to a verified, device-bound passkey."""

from alembic import op

revision = "0035_attendance_keys"
down_revision = "0034_team_calendar"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep opaque ids after account key removal. Every read rechecks live credentials.
    op.execute("ALTER TABLE public.login_sessions ADD COLUMN signer_id uuid")
    op.execute("""
        CREATE TABLE public.attendance_key_events(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, version integer NOT NULL,
            epoch uuid NOT NULL, assignment integer NOT NULL, key_id uuid NOT NULL, ticket uuid NOT NULL,
            state text NOT NULL CHECK(state IN ('pending','approved','revoked')),
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.attendance_key_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.attendance_key_events FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.attendance_key(sid uuid,org uuid,step text,target uuid,expected integer,ref text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; worker public.memberships%ROWTYPE;
            item public.attendance_key_events%ROWTYPE; setup jsonb; signer uuid;
            eligible boolean; current_state text; can_request boolean; matches boolean;
        BEGIN
            IF step IS NULL OR step NOT IN ('view','request','approve','revoke') THEN RETURN NULL; END IF;
            IF step<>'view' THEN PERFORM FROM public.organisations WHERE id=org FOR UPDATE; END IF;
            setup:=public.attendance_setup(sid,org,'view',target,NULL,NULL,NULL,NULL,NULL);
            IF setup IS NULL THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                WHERE s.id=sid AND m.organisation_id=org AND m.terminated_at IS NULL AND NOT m.suspended
                AND ((m.role='employee' AND target IS NULL) OR (m.role='hr' AND target IS NOT NULL AND s.bound_pair));
            IF NOT FOUND OR NOT EXISTS(SELECT FROM public.memberships o JOIN public.users u ON u.id=o.user_id
                WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended AND o.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL) THEN RETURN NULL; END IF;
            target:=coalesce(target,viewer.id);
            SELECT * INTO worker FROM public.memberships WHERE organisation_id=org AND id=target
                AND role='employee' AND NOT suspended AND terminated_at IS NULL;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO item FROM public.attendance_key_events WHERE organisation_id=org AND member_id=target
                ORDER BY version DESC LIMIT 1;
            IF step<>'view' AND expected IS DISTINCT FROM coalesce(item.version,0) THEN RETURN NULL; END IF;

            eligible:=coalesce(setup->>'mode'<>'off' AND setup->>'arrangement'<>'exempt'
                AND setup->>'review'='false',false)
                AND (SELECT count(*) FROM public.passkeys WHERE user_id=worker.user_id AND NOT backup_eligible)>=2;
            SELECT k.id INTO signer FROM public.login_sessions s JOIN public.passkeys k
                ON k.id=s.signer_id AND k.user_id=s.user_id AND NOT k.backup_eligible
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair AND s.user_id=worker.user_id FOR SHARE OF k;
            current_state:=coalesce(item.state,'none');
            IF item.state IN ('pending','approved') AND (NOT eligible OR item.epoch<>worker.site_epoch
                OR item.assignment IS DISTINCT FROM (setup->>'revision')::integer
                OR (item.state='pending' AND item.recorded_at<=clock_timestamp()-interval '15 minutes')
                OR NOT EXISTS(SELECT FROM public.passkeys WHERE id=item.key_id AND user_id=worker.user_id
                    AND NOT backup_eligible FOR SHARE)) THEN current_state:='inactive'; END IF;
            can_request:=eligible AND signer IS NOT NULL AND current_state IN ('none','revoked','inactive')
                AND NOT EXISTS(SELECT FROM public.attendance_key_events WHERE organisation_id=org
                    AND member_id=target AND key_id=signer AND state='revoked');

            IF step='request' THEN
                IF NOT can_request THEN RETURN NULL; END IF;
                item.key_id:=signer; item.ticket:=gen_random_uuid(); item.epoch:=worker.site_epoch;
                item.assignment:=(setup->>'revision')::integer; current_state:='pending';
                can_request:=false;
            ELSIF step='approve' THEN
                IF viewer.role<>'hr' OR viewer.user_id=worker.user_id OR current_state<>'pending'
                    OR ref IS DISTINCT FROM left(replace(item.ticket::text,'-',''),12) THEN RETURN NULL; END IF;
                current_state:='approved';
            ELSIF step='revoke' THEN
                IF item.state IS NULL OR item.state='revoked' THEN RETURN NULL; END IF;
                current_state:='revoked'; can_request:=false;
            END IF;
            IF step<>'view' THEN
                INSERT INTO public.attendance_key_events(organisation_id,member_id,version,epoch,assignment,
                    key_id,ticket,state,actor) VALUES(org,target,expected+1,item.epoch,item.assignment,
                    item.key_id,item.ticket,current_state,viewer.user_id) RETURNING * INTO item;
            END IF;
            matches:=coalesce(signer=item.key_id,false);
            RETURN jsonb_build_object('state',current_state,'version',coalesce(item.version,0),
                'can_request',can_request,'current_key',matches AND current_state IN ('pending','approved'),
                'reference',CASE WHEN matches AND current_state='pending'
                    THEN left(replace(item.ticket::text,'-',''),12) END);
        END $$
    """)
    signature = "public.attendance_key(uuid,uuid,text,uuid,integer,text)"
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError(
        "Preserve attendance key history with a reviewed forward migration."
    )
