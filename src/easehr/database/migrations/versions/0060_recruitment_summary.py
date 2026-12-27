"""Return only current assigned listing totals for a vacancy page."""

from alembic import op

revision = "0060_recruitment_summary"
down_revision = "0059_interview_followup"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION public.recruitment_summary(sid uuid,org uuid,tokens uuid[])
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT coalesce(jsonb_object_agg(l.receipt,stats.data),'{}'::jsonb)
            FROM public.careers_listings l
            JOIN public.vacancy_versions v ON v.receipt=l.receipt AND v.organisation_id=org
            JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=org
            JOIN public.login_sessions s ON s.user_id=m.user_id AND s.id=sid
            CROSS JOIN LATERAL (
                SELECT jsonb_build_object(
                    'applications',count(*),
                    'unreviewed',count(*) FILTER (WHERE r.version IS NULL),
                    'drafts',count(*) FILTER (WHERE r.stage='draft'),
                    'proposals',count(*) FILTER (WHERE i.state='proposed'),
                    'overdue',count(*) FILTER (WHERE i.state='waiting' AND i.expires_at<=now()+interval '5 days'),
                    'upcoming',count(*) FILTER (WHERE i.state='confirmed' AND i.starts_at>now()),
                    'next_start',min(i.starts_at) FILTER (WHERE i.state='confirmed' AND i.starts_at>now())
                ) AS data
                FROM public.candidate_applications a
                LEFT JOIN LATERAL (
                    SELECT version,stage FROM public.candidate_reviews
                    WHERE application_id=a.id ORDER BY version DESC LIMIT 1
                ) r ON true
                LEFT JOIN public.interview_schedules i ON i.application_id=a.id
                    AND i.review_version=r.version AND i.reviewer_id=m.id
                WHERE a.listing_id=l.listing_id AND a.submitted_at>now()-interval '90 days'
            ) stats
            WHERE cardinality(tokens)<=25 AND l.receipt=ANY(tokens) AND v.status='approved'
                AND v.author=m.user_id AND m.site_epoch=l.reviewer_epoch AND m.role='hr'
                AND NOT m.suspended AND m.terminated_at IS NULL
                AND s.method='passkey' AND s.bound_pair AND s.created_at>now()-interval '5 minutes'
                AND public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope'='hr'
        $$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION public.recruitment_summary(uuid,uuid,uuid[])
        FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("""
        GRANT EXECUTE ON FUNCTION public.recruitment_summary(uuid,uuid,uuid[]) TO easehr_mfa
    """)


def downgrade():
    op.execute("DROP FUNCTION public.recruitment_summary(uuid,uuid,uuid[])")
