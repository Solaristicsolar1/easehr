"""Version-specific employee receipts and leave-aware reminders."""

from alembic import op

revision = "0045_policy_receipts"
down_revision = "0044_policy_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.policy_receipts(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, actor uuid NOT NULL,
            file_id uuid NOT NULL REFERENCES public.policy_versions(file_id),
            acknowledged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,file_id,member_id,actor),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.policy_receipts ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.policy_receipts FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.pause_policy_prompt(org uuid, who uuid, stamp timestamptz)
        RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS(SELECT FROM public.leave_requests
                WHERE organisation_id=org AND member_id=who AND state='approved'
                AND (stamp AT TIME ZONE 'UTC')::date BETWEEN starts AND ends)
            OR EXISTS(SELECT FROM public.partial_leave_requests
                WHERE organisation_id=org AND member_id=who AND state='approved'
                AND begins<=stamp AND finishes>stamp)
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.pause_policy_prompt(uuid,uuid,timestamptz) FROM PUBLIC"
    )
    op.execute("""
        CREATE FUNCTION public.policy_inbox(sid uuid, org uuid, step text, series uuid,
            revision integer, asset uuid, cursor_id uuid) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; library jsonb; stamp timestamptz;
            entries jsonb; remaining integer; paused boolean; target jsonb; page jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','reminders','acknowledge','receipts')
                THEN RETURN NULL; END IF;
            -- Reuse the library's bound passkey, active owner, tenant locks and file rules.
            library:=public.company_policies(sid,org,CASE WHEN step='receipts' THEN 'history' ELSE 'list' END,
                series,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
            IF library IS NULL THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.memberships m ON m.user_id=s.user_id AND m.organisation_id=org
                WHERE s.id=sid;
            IF NOT FOUND THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            IF step IN ('acknowledge','receipts') THEN
                SELECT item INTO target FROM jsonb_array_elements(library->'items') item
                    WHERE (item->>'file_id')::uuid=asset AND (item->>'policy_id')::uuid=series
                    AND (item->>'version')::integer=revision AND item->>'status'='approved';
                IF NOT FOUND OR NOT EXISTS(SELECT FROM public.file_scopes f
                    WHERE f.organisation_id=org AND f.file_id=asset AND f.kind='policy'
                    AND f.audience='company' AND f.revoked_at IS NULL
                    AND f.approved_at<=stamp AND f.expires_at>stamp) THEN RETURN NULL; END IF;
            END IF;
            IF step='receipts' THEN
                IF viewer.role<>'hr' THEN RETURN NULL; END IF;
                SELECT coalesce(jsonb_agg(to_jsonb(row_data) ORDER BY row_data.id),'[]'::jsonb)
                INTO page FROM (
                    SELECT m.id,m.display_name AS name,m.employee_number AS number,r.acknowledged_at,
                        r.acknowledged_at IS NULL AND public.pause_policy_prompt(org,m.id,stamp) AS paused
                    FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    LEFT JOIN public.policy_receipts r ON r.organisation_id=org AND r.file_id=asset
                        AND r.member_id=m.id AND r.actor=m.user_id
                    WHERE m.organisation_id=org AND m.role='employee' AND NOT m.suspended
                        AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                        AND (cursor_id IS NULL OR m.id>cursor_id)
                        AND public.policy_facts(org,m.id) @> ((target->'audience')-'topic')
                    ORDER BY m.id LIMIT 51
                ) row_data;
                RETURN jsonb_build_object('items',jsonb_build_array(target),'people',page-50,
                    'next',CASE WHEN jsonb_array_length(page)>50 THEN page->49->>'id' END);
            END IF;
            IF viewer.role<>'employee' THEN
                IF step='list' THEN RETURN library; END IF;
                RETURN NULL;
            END IF;
            IF step='acknowledge' THEN
                INSERT INTO public.policy_receipts(organisation_id,file_id,member_id,actor)
                    VALUES(org,asset,viewer.id,viewer.user_id) ON CONFLICT DO NOTHING;
            END IF;
            paused:=public.pause_policy_prompt(org,viewer.id,stamp);
            SELECT coalesce(jsonb_agg(item || jsonb_build_object('acknowledged_at',r.acknowledged_at)
                       ORDER BY idx),'[]'::jsonb),count(*) FILTER (WHERE r.acknowledged_at IS NULL)
                INTO entries,remaining
                FROM jsonb_array_elements(library->'items') WITH ORDINALITY AS v(item,idx)
                LEFT JOIN public.policy_receipts r ON r.organisation_id=org
                    AND r.member_id=viewer.id AND r.actor=viewer.user_id
                    AND r.file_id=(item->>'file_id')::uuid;
            IF step='reminders' THEN
                RETURN jsonb_build_object('pending',CASE WHEN paused THEN 0 ELSE remaining END);
            END IF;
            RETURN library || jsonb_build_object('items',entries,'paused',paused,
                'pending',CASE WHEN paused THEN 0 ELSE remaining END);
        END $$
    """)
    fn = "public.policy_inbox(uuid,uuid,text,uuid,integer,uuid,uuid)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve employee policy receipts.")
