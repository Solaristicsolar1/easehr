"""Read-only, direct-report availability in a single consistent snapshot."""

from alembic import op

revision = "0034_team_calendar"
down_revision = "0033_partial_leave"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.team_calendar(sid uuid, org uuid, first_day date, cursor_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp SET timezone='UTC' AS $$
        WITH viewer AS (
            SELECT m.id,m.site_epoch FROM public.login_sessions s
            JOIN public.users u ON u.id=s.user_id JOIN public.memberships m ON m.user_id=u.id
            WHERE s.id=sid AND s.bound_pair AND s.created_at>statement_timestamp()-interval '5 minutes'
                AND s.last_seen>statement_timestamp()-interval '15 minutes'
                AND first_day BETWEEN date '2000-01-01' AND date '9998-12-31'
                AND m.organisation_id=org AND m.role='manager' AND NOT m.suspended
                AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND EXISTS(SELECT FROM public.memberships o JOIN public.users owner ON owner.id=o.user_id
                    WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended
                    AND o.terminated_at IS NULL AND owner.disabled_at IS NULL AND owner.email_verified_at IS NOT NULL)
        ), reports AS (
            SELECT m.id,m.display_name,m.site_epoch FROM viewer v
            JOIN public.memberships m ON m.manager_id=v.id JOIN public.users u ON u.id=m.user_id
            WHERE m.organisation_id=org AND m.role='employee' AND NOT m.suspended
                AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND (cursor_id IS NULL OR m.id>cursor_id) ORDER BY m.id LIMIT 21
        ), team AS (
            SELECT * FROM reports ORDER BY id LIMIT 20
        ), shifts AS (
            -- Resolve revisions before filtering clears or checking access.
            SELECT e.* FROM team t CROSS JOIN viewer v CROSS JOIN LATERAL (
                SELECT DISTINCT ON(day) * FROM public.schedule_events
                WHERE organisation_id=org AND member_id=t.id AND day BETWEEN first_day-2 AND first_day+7
                ORDER BY day,version DESC
            ) e WHERE e.epoch=t.site_epoch AND e.kind<>'clear' AND (e.kind<>'onsite' OR
                NOT EXISTS (
                    SELECT FROM (VALUES (t.id,t.site_epoch,e.grant_version),(v.id,v.site_epoch,NULL)) a(id,badge,rev)
                    WHERE NOT EXISTS (
                        SELECT FROM (SELECT * FROM public.site_access_events
                            WHERE organisation_id=org AND member_id=a.id AND code=e.site
                            ORDER BY version DESC LIMIT 1) g
                        JOIN public.locations l ON l.organisation_id=org AND l.code=g.code AND l.active
                            AND l.version=g.site_version AND l.zone=e.zone
                        WHERE g.epoch=a.badge AND (a.rev IS NULL OR g.version=a.rev)
                            AND g.until_date>=statement_timestamp()::date AND g.until_date+1>=e.finishes
                    )
                ))
        ), events AS (
            SELECT member_id,kind,begins,finishes,zone FROM shifts
            UNION ALL SELECT t.id,'duty',d.begins,d.finishes,d.zone FROM team t
                JOIN public.official_duties d ON d.member_id=t.id AND d.organisation_id=org
                WHERE d.state='approved' AND d.epoch=t.site_epoch
                    AND d.begins<first_day+7 AND d.finishes>first_day
            UNION ALL SELECT t.id,'leave',r.starts::timestamptz,(r.ends+1)::timestamptz,'UTC' FROM team t
                JOIN public.leave_requests r ON r.member_id=t.id AND r.organisation_id=org
                WHERE r.state='approved' AND r.starts<first_day+7 AND r.ends>=first_day
            UNION ALL SELECT t.id,'partial',p.begins,p.finishes,'UTC' FROM team t
                JOIN public.partial_leave_requests p ON p.member_id=t.id AND p.organisation_id=org
                WHERE p.state='approved' AND p.manager_id=(SELECT id FROM viewer)
                    AND p.begins<first_day+7 AND p.finishes>first_day
        ), slices AS (
            SELECT member_id,kind,zone,first_day+i AS day,
                greatest(begins,(first_day+i)::timestamptz) AS b,
                least(finishes,(first_day+i+1)::timestamptz) AS f
            FROM events CROSS JOIN generate_series(0,6) i
            WHERE begins<first_day+i+1 AND finishes>first_day+i
        ), boundaries AS (
            SELECT member_id,day,b FROM slices UNION SELECT member_id,day,f FROM slices
        ), spans AS (
            SELECT *,lead(b) OVER(PARTITION BY member_id,day ORDER BY b) AS f FROM boundaries
        ), blocks AS (
            SELECT s.member_id,s.day,s.b,s.f,
                bool_or(e.kind IN ('leave','partial')) AS away,
                bool_or(e.kind='leave') AS whole,
                bool_or(e.kind='duty') AS duty,
                bool_or(e.kind='rest') AS rest,
                max(e.kind) FILTER(WHERE e.kind IN ('remote','onsite')) AS shift,
                bool_or(CASE WHEN e.kind IN ('remote','onsite','duty') THEN
                    public.is_holiday(org,(s.b AT TIME ZONE e.zone)::date) OR
                    public.is_holiday(org,((s.f-interval '1 microsecond') AT TIME ZONE e.zone)::date)
                    ELSE false END) AS holiday
            FROM spans s JOIN slices e ON e.member_id=s.member_id AND e.day=s.day AND e.b<=s.b AND e.f>=s.f
            GROUP BY s.member_id,s.day,s.b,s.f
        ), agendas AS (
            SELECT member_id,jsonb_agg(jsonb_build_object(
                'day',to_char(day,'YYYY-MM-DD'),'start',to_char(b,'HH24:MI'),
                'end',CASE WHEN f::date>day THEN '24:00' ELSE to_char(f,'HH24:MI') END,
                'kind',CASE WHEN away THEN 'leave' WHEN duty THEN 'duty' WHEN rest THEN 'rest' ELSE shift END,
                'review',holiday OR (duty AND (away OR rest)) OR (whole AND shift IS NOT NULL)
            ) ORDER BY b) AS items FROM blocks GROUP BY member_id
        )
        SELECT jsonb_build_object('people',coalesce((SELECT jsonb_agg(jsonb_build_object(
            'name',t.display_name,'items',coalesce(a.items,'[]')) ORDER BY t.id)
            FROM team t LEFT JOIN agendas a ON a.member_id=t.id),'[]'),
            'next',CASE WHEN (SELECT count(*) FROM reports)>20 THEN
                (SELECT id FROM team ORDER BY id DESC LIMIT 1) END) FROM viewer
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.team_calendar(uuid,uuid,date,uuid) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.team_calendar(uuid,uuid,date,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION public.team_calendar(uuid,uuid,date,uuid)")
