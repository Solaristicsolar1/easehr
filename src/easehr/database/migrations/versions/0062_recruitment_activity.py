"""Keep idempotent supervisor observations for the life of an application."""

from alembic import op

revision = "0062_recruitment_activity"
down_revision = "0061_recruitment_signals"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.recruitment_observations(
            application_id uuid REFERENCES public.candidate_applications(id) ON DELETE CASCADE,
            review_version integer NOT NULL,
            generation integer NOT NULL,
            step text NOT NULL CHECK(step IN ('read_application','review_invitation','choose_time','check_reply')),
            detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(application_id,review_version,generation,step))
    """)
    op.execute("ALTER TABLE public.recruitment_observations ENABLE ROW LEVEL SECURITY")
    op.execute("""
        REVOKE ALL ON public.recruitment_observations FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("""
        CREATE FUNCTION public.observe_recruitment(key_tag bytea,batch jsonb)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            INSERT INTO public.recruitment_observations(application_id,review_version,generation,step)
            SELECT a.id,coalesce(r.version,0),coalesce(i.generation,0),b.step
            FROM jsonb_to_recordset(batch) AS b(company uuid,token uuid,step text)
            JOIN public.careers_listings l ON l.receipt=b.token AND l.intake_tag=key_tag
            JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=b.company
            JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=v.organisation_id
            JOIN public.users u ON u.id=m.user_id
            JOIN public.candidate_applications a ON a.listing_id=l.listing_id
            LEFT JOIN LATERAL (
                SELECT version,stage FROM public.candidate_reviews
                WHERE application_id=a.id ORDER BY version DESC LIMIT 1
            ) r ON true
            LEFT JOIN public.interview_schedules i ON i.application_id=a.id
                AND i.review_version=r.version AND i.reviewer_id=m.id
            WHERE jsonb_array_length(batch)<=100 AND v.status='approved'
                AND v.author=m.user_id AND m.site_epoch=l.reviewer_epoch AND m.role='hr'
                AND NOT m.suspended AND m.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND a.submitted_at>now()-interval '90 days'
                AND CASE b.step
                    WHEN 'read_application' THEN r.version IS NULL
                    WHEN 'review_invitation' THEN r.stage='draft'
                    WHEN 'choose_time' THEN i.state='proposed'
                    WHEN 'check_reply' THEN i.state='waiting' AND i.expires_at<=now()+interval '5 days'
                    ELSE false END
            ORDER BY a.id,b.step
            ON CONFLICT DO NOTHING
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.recruitment_activity(sid uuid,org uuid,key_tag bytea)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope'
                IS DISTINCT FROM 'hr' THEN RETURN NULL; END IF;
            RETURN (WITH observations AS (
                SELECT l.receipt,l.posting->>'title' AS title,o.step,o.detected_at,
                    CASE
                        WHEN o.step IN ('read_application','review_invitation')
                            THEN coalesce(r.stage,'pending')
                        WHEN r.version IS NOT NULL OR i.application_id IS NULL THEN 'changed'
                        WHEN i.state='cancelled' THEN 'cancelled'
                        WHEN i.state='confirmed' THEN 'confirmed'
                        WHEN i.generation<>o.generation THEN 'replaced'
                        WHEN i.state='declined' THEN 'declined'
                        WHEN o.step='check_reply' AND i.state='proposed' THEN 'replied'
                        ELSE 'pending'
                    END AS outcome
                FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                JOIN public.careers_listings l ON l.reviewer_id=m.id AND l.reviewer_epoch=m.site_epoch
                JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=org
                JOIN public.candidate_applications a ON a.listing_id=l.listing_id
                JOIN public.recruitment_observations o ON o.application_id=a.id
                LEFT JOIN public.candidate_reviews r ON r.application_id=a.id AND r.version=o.review_version+1
                LEFT JOIN public.interview_schedules i ON i.application_id=a.id
                    AND i.review_version=o.review_version AND i.reviewer_id=m.id
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                    AND s.created_at>clock_timestamp()-interval '5 minutes'
                    AND s.last_seen>clock_timestamp()-interval '15 minutes'
                    AND m.role='hr' AND NOT m.suspended AND m.terminated_at IS NULL
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                    AND l.intake_tag=key_tag AND v.author=m.user_id AND v.status='approved'
                    AND a.submitted_at>now()-interval '90 days'
            ), grouped AS (
                SELECT receipt,title,step,outcome,count(*) AS total,max(detected_at) AS seen
                FROM observations GROUP BY receipt,title,step,outcome
            ), recent AS (
                SELECT * FROM grouped ORDER BY seen DESC,receipt,step,outcome LIMIT 10
            )
            SELECT jsonb_build_object(
                'pending',count(*) FILTER(WHERE outcome='pending'),
                'approvals',count(*) FILTER(WHERE outcome='pending' AND step='review_invitation'),
                'items',coalesce((SELECT jsonb_agg(to_jsonb(t)-'receipt'
                    ORDER BY seen DESC,receipt,step,outcome) FROM recent t),'[]'::jsonb))
            FROM observations);
        END $$
    """)
    for fn in (
        "observe_recruitment(bytea,jsonb)",
        "recruitment_activity(uuid,uuid,bytea)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_mfa")


def downgrade():
    raise RuntimeError(
        "Preserve recruitment observations until their applications expire."
    )
