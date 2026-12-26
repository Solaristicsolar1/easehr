"""Private vacancy submissions and version-specific owner decisions."""

from alembic import op

revision = "0051_vacancy_review"
down_revision = "0050_agent_activity"
branch_labels = None
depends_on = None

FUNCTION = (
    "public.vacancy_review(uuid,uuid,text,uuid,integer,uuid,bytea,date,text,uuid)"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.vacancy_versions(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            vacancy_id uuid NOT NULL, version integer NOT NULL CHECK(version BETWEEN 1 AND 25),
            receipt uuid NOT NULL CONSTRAINT uq_vacancy_versions_receipt UNIQUE,
            sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 29 AND 40000),
            closes_on date NOT NULL, author uuid NOT NULL,
            submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            status text NOT NULL CHECK(status IN ('pending','returned','approved','withdrawn')),
            reason text CHECK(reason IN ('duties','criteria','terms','deadline')),
            reviewer uuid, decided_at timestamptz, withdrawn_by uuid, withdrawn_at timestamptz,
            PRIMARY KEY(organisation_id,vacancy_id,version),
            CHECK(author<>reviewer),
            CHECK((status='returned')=(reason IS NOT NULL)),
            CHECK((status='pending' AND reviewer IS NULL AND decided_at IS NULL)
                OR (status<>'pending' AND reviewer IS NOT NULL AND decided_at IS NOT NULL)),
            CHECK((status='withdrawn')=(withdrawn_at IS NOT NULL AND withdrawn_by IS NOT NULL)))
    """)
    op.execute("ALTER TABLE public.vacancy_versions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.vacancy_versions FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.vacancy_review(sid uuid,org uuid,step text,job uuid,rev integer,
            token uuid,payload bytea,closing date,feedback text,cursor_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE viewer public.memberships%ROWTYPE; previous public.vacancy_versions%ROWTYPE;
            stamp timestamptz; today date; entries jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','history','submit','approve','return','withdraw')
                OR (step<>'list' AND job IS NULL) THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND m.role IN ('hr','root_owner') AND m.terminated_at IS NULL AND NOT m.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step NOT IN ('list','history') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
                SELECT * INTO previous FROM public.vacancy_versions
                    WHERE organisation_id=org AND vacancy_id=job ORDER BY version DESC LIMIT 1;
            END IF;
            stamp:=clock_timestamp();
            today:=(stamp AT TIME ZONE 'UTC')::date;
            IF step='submit' THEN
                IF viewer.role<>'hr' OR payload IS NULL OR token IS NULL OR closing IS NULL
                    OR closing NOT BETWEEN today+1 AND today+365
                    OR rev IS DISTINCT FROM coalesce(previous.version,0)+1 OR rev>25
                    OR (rev>1 AND previous.status NOT IN ('returned','withdrawn'))
                    THEN RETURN NULL; END IF;
                INSERT INTO public.vacancy_versions(organisation_id,vacancy_id,version,receipt,
                    sealed,closes_on,author,status)
                    VALUES(org,job,rev,token,payload,closing,viewer.user_id,'pending');
            ELSIF step IN ('approve','return','withdraw') THEN
                IF viewer.role<>'root_owner' OR previous.receipt IS NULL
                    OR previous.version IS DISTINCT FROM rev OR previous.receipt IS DISTINCT FROM token
                    OR previous.author=viewer.user_id THEN RETURN NULL; END IF;
                IF step='withdraw' THEN
                    IF previous.status<>'approved' THEN RETURN NULL; END IF;
                    UPDATE public.vacancy_versions SET status='withdrawn',withdrawn_at=stamp,
                        withdrawn_by=viewer.user_id WHERE organisation_id=org AND receipt=token;
                ELSE
                    IF previous.status<>'pending' OR (step='approve' AND previous.closes_on<today)
                        OR (step='return')<>(feedback IS NOT NULL) THEN RETURN NULL; END IF;
                    UPDATE public.vacancy_versions SET status=CASE WHEN step='approve' THEN 'approved'
                        ELSE 'returned' END,reason=feedback,reviewer=viewer.user_id,decided_at=stamp
                        WHERE organisation_id=org AND receipt=token;
                END IF;
            END IF;
            SELECT coalesce(jsonb_agg(to_jsonb(entry) ORDER BY vacancy_id,version DESC),'[]'::jsonb)
                INTO entries FROM (
                    SELECT v.vacancy_id,v.version,v.receipt,v.closes_on,v.submitted_at,v.decided_at,
                        v.withdrawn_at,v.status,v.reason,v.closes_on<today AS expired,
                        encode(v.sealed,'base64') AS sealed
                    FROM public.vacancy_versions v WHERE v.organisation_id=org AND
                        CASE WHEN step='list' THEN (cursor_id IS NULL OR v.vacancy_id>cursor_id)
                            AND NOT EXISTS(SELECT FROM public.vacancy_versions newer
                                WHERE newer.organisation_id=org AND newer.vacancy_id=v.vacancy_id
                                AND newer.version>v.version)
                        ELSE v.vacancy_id=job END
                    ORDER BY v.vacancy_id,v.version DESC LIMIT 26
                ) entry;
            IF step<>'list' AND jsonb_array_length(entries)=0 THEN RETURN NULL; END IF;
            RETURN jsonb_build_object('items',entries-25,'next',CASE WHEN jsonb_array_length(entries)>25
                THEN entries->24->>'vacancy_id' END);
        END $$
    """)
    op.execute(
        f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve vacancy review records.")
