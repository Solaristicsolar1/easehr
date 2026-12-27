"""Bounded local recruitment monitoring without access to applicant content."""

from alembic import op

revision = "0061_recruitment_signals"
down_revision = "0060_recruitment_summary"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION public.recruitment_signals(key_tag bytea,companies uuid[],cursor_id uuid)
        RETURNS TABLE(company uuid,token uuid,flags jsonb)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            WITH page AS MATERIALIZED (
                SELECT v.organisation_id,l.receipt,l.listing_id,l.reviewer_id
                FROM public.careers_listings l
                JOIN public.vacancy_versions v ON v.receipt=l.receipt
                JOIN public.memberships m ON m.id=l.reviewer_id AND m.organisation_id=v.organisation_id
                JOIN public.users u ON u.id=m.user_id
                WHERE cardinality(companies)<=100 AND v.organisation_id=ANY(companies)
                    AND l.intake_tag=key_tag AND v.status='approved'
                    AND (cursor_id IS NULL OR l.receipt>cursor_id)
                    AND v.author=m.user_id AND m.site_epoch=l.reviewer_epoch AND m.role='hr'
                    AND NOT m.suspended AND m.terminated_at IS NULL
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                ORDER BY l.receipt LIMIT 100
            )
            SELECT p.organisation_id,p.receipt,jsonb_build_object(
                'overdue',coalesce(bool_or(i.state='waiting' AND i.expires_at<=now()+interval '5 days'),false),
                'proposals',coalesce(bool_or(i.state='proposed'),false),
                'drafts',coalesce(bool_or(r.stage='draft'),false),
                'unreviewed',bool_or(a.id IS NOT NULL AND r.version IS NULL))
            FROM page p
            LEFT JOIN public.candidate_applications a ON a.listing_id=p.listing_id
                AND a.submitted_at>now()-interval '90 days'
            LEFT JOIN LATERAL (
                SELECT version,stage FROM public.candidate_reviews
                WHERE application_id=a.id ORDER BY version DESC LIMIT 1
            ) r ON true
            LEFT JOIN public.interview_schedules i ON i.application_id=a.id
                AND i.review_version=r.version AND i.reviewer_id=p.reviewer_id
            GROUP BY p.organisation_id,p.receipt ORDER BY p.receipt
        $$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION public.recruitment_signals(bytea,uuid[],uuid)
        FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("""
        GRANT EXECUTE ON FUNCTION public.recruitment_signals(bytea,uuid[],uuid) TO easehr_mfa
    """)


def downgrade():
    op.execute("DROP FUNCTION public.recruitment_signals(bytea,uuid[],uuid)")
