"""Sealed employee files and access decisions."""

from alembic import op

revision = "0019_documents"
down_revision = "0018_workforce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.employee_documents(
            id uuid PRIMARY KEY, organisation_id uuid NOT NULL, member_id uuid NOT NULL,
            category varchar(16) NOT NULL CHECK(category IN ('contract','certificate','letter')),
            expires_on date NOT NULL, sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 29 AND 2097180),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(), revoked_at timestamptz,
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute(
        "CREATE INDEX document_scope ON public.employee_documents(organisation_id,member_id)"
    )
    op.execute("""
        CREATE TABLE public.document_events(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), actor uuid NOT NULL,
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, document_id uuid,
            action varchar(16) NOT NULL, allowed boolean NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp())
    """)
    op.execute("ALTER TABLE public.employee_documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.document_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.employee_documents,public.document_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.documents(sid uuid, org uuid, member uuid, step text, doc uuid,
            kind text, expiry date, payload bytea) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; actor_role text; employee uuid; employee_role text; hr boolean;
            result jsonb; stored public.employee_documents%ROWTYPE; today date;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','prepare','upload','read','download','revoke','blocked')
                THEN RETURN NULL; END IF;
            SELECT s.user_id INTO person FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL;
            IF NOT FOUND THEN RETURN NULL; END IF;
            <<decision>>
            BEGIN
                SELECT role INTO actor_role FROM public.memberships WHERE organisation_id=org
                    AND user_id=person AND NOT suspended FOR SHARE;
                IF NOT FOUND THEN EXIT decision; END IF;
                PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                IF NOT FOUND THEN EXIT decision; END IF;
                SELECT m.user_id,m.role INTO employee,employee_role
                    FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.id=member AND NOT m.suspended
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR UPDATE OF m;
                IF NOT FOUND THEN EXIT decision; END IF;
                hr:=actor_role='hr' AND employee_role='employee' AND person<>employee;
                IF NOT hr AND person<>employee THEN EXIT decision; END IF;
                PERFORM FROM public.login_sessions WHERE id=sid AND user_id=person AND bound_pair
                    AND created_at>clock_timestamp()-interval '5 minutes'
                    AND last_seen>clock_timestamp()-interval '15 minutes';
                IF NOT FOUND THEN EXIT decision; END IF;
                today:=(clock_timestamp() AT TIME ZONE 'UTC')::date;
                IF step='list' THEN
                    SELECT jsonb_build_object('manage',hr,'files',coalesce(jsonb_agg(
                        jsonb_build_object('id',id,'category',category,'expires_on',expires_on)
                        ORDER BY created_at DESC),'[]'::jsonb)) INTO result
                    FROM public.employee_documents WHERE organisation_id=org AND member_id=member
                        AND revoked_at IS NULL AND expires_on>today;
                ELSIF step IN ('prepare','upload') AND hr AND expiry BETWEEN today+1 AND today+365
                    AND kind IN ('contract','certificate','letter') THEN
                    IF (SELECT count(*) FROM public.employee_documents WHERE organisation_id=org AND member_id=member
                        AND revoked_at IS NULL AND expires_on>today)>=20 THEN EXIT decision; END IF;
                    IF step='upload' THEN
                        IF NOT public.take_verification_slot(sha256(convert_to('document:'||org::text,'UTF8')),50,interval '1 day')
                            THEN EXIT decision; END IF;
                        INSERT INTO public.employee_documents(id,organisation_id,member_id,category,expires_on,sealed)
                            VALUES(doc,org,member,kind,expiry,payload);
                    END IF;
                    result:=jsonb_build_object('id',doc);
                ELSIF step IN ('read','download','revoke') THEN
                    SELECT * INTO stored FROM public.employee_documents WHERE id=doc AND organisation_id=org
                        AND member_id=member AND revoked_at IS NULL AND expires_on>today FOR UPDATE;
                    IF NOT FOUND THEN EXIT decision; END IF;
                    IF step='read' THEN
                        result:=jsonb_build_object('category',stored.category,'expires_on',stored.expires_on,
                            'sealed',encode(stored.sealed,'base64'));
                    ELSIF step='download' AND stored.category=kind AND stored.expires_on=expiry
                        AND sha256(stored.sealed)=payload THEN
                        result:=jsonb_build_object('id',doc);
                    ELSIF step='revoke' AND hr THEN
                        UPDATE public.employee_documents SET revoked_at=clock_timestamp() WHERE id=doc;
                        result:=jsonb_build_object('id',doc);
                    END IF;
                END IF;
            END decision;
            INSERT INTO public.document_events(actor,organisation_id,member_id,document_id,action,allowed)
                VALUES(person,org,member,doc,step,result IS NOT NULL);
            RETURN result;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.documents(uuid,uuid,uuid,text,uuid,text,date,bytea) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.documents(uuid,uuid,uuid,text,uuid,text,date,bytea) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError(
        "A downgrade would destroy documents and audit evidence. Use a reviewed forward migration."
    )
