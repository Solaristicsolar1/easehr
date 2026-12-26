"""Optional private applications assigned to the vacancy author."""

from alembic import op

revision = "0053_candidate_intake"
down_revision = "0052_careers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.careers_listings
            ADD COLUMN cv_mode text CHECK(cv_mode IN ('none','optional','required')),
            ADD COLUMN note_required boolean NOT NULL DEFAULT false,
            ADD COLUMN reviewer_id uuid, ADD COLUMN reviewer_epoch uuid,
            ADD COLUMN intake_tag bytea CHECK(octet_length(intake_tag)=32)
    """)
    op.execute("""
        CREATE TABLE public.candidate_applications(
            id uuid PRIMARY KEY, listing_id uuid NOT NULL REFERENCES public.careers_listings(listing_id) ON DELETE CASCADE,
            email_tag bytea NOT NULL CHECK(octet_length(email_tag)=32),
            details bytea NOT NULL CHECK(octet_length(details) BETWEEN 29 AND 12000),
            cv bytea CHECK(octet_length(cv) BETWEEN 29 AND 2097180),
            submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_candidate_applications_listing_id_email_tag UNIQUE(listing_id,email_tag))
    """)
    op.execute("ALTER TABLE public.candidate_applications ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.candidate_applications FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.publish_for_intake(sid uuid,org uuid,job uuid,rev integer,
            token uuid,closing date,region text,content jsonb,mode text,required_note boolean,tag bytea)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE reviewer public.memberships%ROWTYPE;
        BEGIN
            IF mode IS NOT NULL THEN
                IF mode NOT IN ('none','optional','required') OR tag IS NULL THEN RETURN false; END IF;
                SELECT m.* INTO reviewer FROM public.vacancy_versions v
                    JOIN public.memberships m ON m.organisation_id=org AND m.user_id=v.author
                    JOIN public.users u ON u.id=m.user_id
                    WHERE v.organisation_id=org AND v.receipt=token AND m.role='hr'
                    AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                    AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                IF NOT FOUND THEN RETURN false; END IF;
                IF mode<>'none' AND (SELECT cvs FROM public.file_rules WHERE organisation_id=org
                    ORDER BY version DESC LIMIT 1) IS NOT TRUE THEN RETURN false; END IF;
            END IF;
            IF NOT public.publish_vacancy(sid,org,job,rev,token,closing,region,content) THEN RETURN false; END IF;
            UPDATE public.careers_listings SET cv_mode=mode,note_required=required_note,
                reviewer_id=reviewer.id,reviewer_epoch=reviewer.site_epoch,intake_tag=tag WHERE receipt=token;
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.application_links(sid uuid,org uuid,tokens uuid[]) RETURNS jsonb
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT coalesce(jsonb_object_agg(entry.key,entry.value || jsonb_build_object(
                'mode',l.cv_mode,'note_required',l.note_required,
                'assigned',EXISTS(SELECT FROM public.memberships m JOIN public.login_sessions s
                    ON s.user_id=m.user_id WHERE s.id=sid AND m.organisation_id=org
                    AND m.id=l.reviewer_id AND m.site_epoch=l.reviewer_epoch AND m.role='hr'))),'{}'::jsonb)
            FROM jsonb_each(public.careers_links(sid,org,tokens)) entry
            JOIN public.careers_listings l ON l.receipt=entry.key::uuid
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.intake_gate(company uuid,listing uuid,tag bytea,reserve boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE org uuid; mode text; note boolean;
        BEGIN
            SELECT o.id,l.cv_mode,l.note_required INTO org,mode,note
                FROM public.organisations o JOIN public.vacancy_versions v ON v.organisation_id=o.id
                JOIN public.careers_listings l ON l.receipt=v.receipt
                JOIN public.memberships m ON m.organisation_id=o.id AND m.id=l.reviewer_id
                JOIN public.users u ON u.id=m.user_id
                WHERE o.careers_id=company AND l.listing_id=listing AND l.intake_tag=tag
                AND l.cv_mode IS NOT NULL AND v.status='approved' AND v.closes_on=l.closes_on
                AND v.closes_on>=(clock_timestamp() AT TIME ZONE 'UTC')::date
                AND m.user_id=v.author AND m.role='hr' AND m.site_epoch=l.reviewer_epoch
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL FOR SHARE OF o,v,l,m,u;
            IF NOT FOUND OR public.careers_page(company,listing,NULL) IS NULL THEN RETURN NULL; END IF;
            IF mode<>'none' AND (SELECT cvs FROM public.file_rules WHERE organisation_id=org
                ORDER BY version DESC LIMIT 1) IS NOT TRUE THEN
                IF mode='required' THEN RETURN NULL; END IF;
                mode:='none';
            END IF;
            IF reserve AND NOT public.take_verification_slot(sha256('candidate:'::bytea || uuid_send(listing)),30,interval '1 minute')
                THEN RETURN NULL; END IF;
            RETURN jsonb_build_object('org',org,'mode',mode,'note',note);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.accept_candidate(company uuid,listing uuid,tag bytea,app_id uuid,
            fingerprint bytea,encrypted bytea,has_note boolean,document bytea)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE gate jsonb;
        BEGIN
            gate:=public.intake_gate(company,listing,tag,false);
            IF gate IS NULL OR ((gate->>'note')::boolean AND has_note IS NOT TRUE)
                OR (gate->>'mode'='required' AND document IS NULL)
                OR (gate->>'mode'='none' AND document IS NOT NULL) THEN RETURN NULL; END IF;
            INSERT INTO public.candidate_applications(id,listing_id,email_tag,details,cv)
                VALUES(app_id,listing,fingerprint,encrypted,document)
                ON CONFLICT(listing_id,email_tag) DO NOTHING;
            IF NOT FOUND THEN RETURN 'duplicate'; END IF;
            IF document IS NOT NULL THEN
                INSERT INTO public.file_scopes(organisation_id,file_id,kind,audience,member_id,
                    member_epoch,application_id,approved_at,expires_at)
                    SELECT (gate->>'org')::uuid,app_id,'cv','reviewer',reviewer_id,reviewer_epoch,
                        app_id,clock_timestamp(),clock_timestamp()+interval '90 days'
                    FROM public.careers_listings WHERE listing_id=listing;
            END IF;
            RETURN 'accepted';
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.review_candidates(sid uuid,org uuid,listing uuid,app_id uuid,cursor_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE entries jsonb; target bytea;
        BEGIN
            IF (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope')
                IS DISTINCT FROM 'hr' THEN RETURN NULL; END IF;
            PERFORM FROM public.careers_listings l JOIN public.vacancy_versions v ON v.receipt=l.receipt
                JOIN public.memberships m ON m.organisation_id=org AND m.id=l.reviewer_id
                JOIN public.login_sessions s ON s.user_id=m.user_id AND s.id=sid
                WHERE l.listing_id=listing AND v.organisation_id=org AND v.author=m.user_id
                AND m.site_epoch=l.reviewer_epoch AND m.terminated_at IS NULL
                AND s.method='passkey' AND s.bound_pair FOR SHARE OF m;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF app_id IS NOT NULL THEN
                IF public.file_access(sid,org,'read',NULL,NULL,NULL,NULL,NULL,NULL,'cv',app_id,app_id)
                    IS NULL THEN RETURN NULL; END IF;
                SELECT a.cv INTO target FROM public.candidate_applications a
                    WHERE a.id=app_id AND a.listing_id=listing AND a.submitted_at>clock_timestamp()-interval '90 days';
                IF target IS NULL THEN RETURN NULL; END IF;
                RETURN jsonb_build_object('cv',encode(target,'base64'));
            END IF;
            SELECT coalesce(jsonb_agg(to_jsonb(entry) ORDER BY id),'[]'::jsonb) INTO entries FROM (
                SELECT a.id,a.submitted_at,encode(a.details,'base64') AS details,
                    a.cv IS NOT NULL AND public.file_access(sid,org,'read',NULL,NULL,NULL,NULL,NULL,NULL,
                        'cv',a.id,a.id) IS NOT NULL AS has_cv
                FROM public.candidate_applications a WHERE a.listing_id=listing
                AND a.submitted_at>clock_timestamp()-interval '90 days'
                AND (cursor_id IS NULL OR a.id>cursor_id) ORDER BY a.id LIMIT 21
            ) entry;
            RETURN jsonb_build_object('items',entries-20,'next',CASE WHEN jsonb_array_length(entries)>20
                THEN entries->19->>'id' END);
        END $$
    """)
    for fn, role in (
        (
            "publish_for_intake(uuid,uuid,uuid,integer,uuid,date,text,jsonb,text,boolean,bytea)",
            "easehr_mfa",
        ),
        ("application_links(uuid,uuid,uuid[])", "easehr_mfa"),
        ("intake_gate(uuid,uuid,bytea,boolean)", "easehr_runtime"),
        (
            "accept_candidate(uuid,uuid,bytea,uuid,bytea,bytea,boolean,bytea)",
            "easehr_runtime",
        ),
        ("review_candidates(uuid,uuid,uuid,uuid,uuid)", "easehr_mfa"),
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO {role}")


def downgrade() -> None:
    raise RuntimeError("Preserve applications and review permissions.")
