"""Read-only company briefing. Only counts cross the database boundary."""

from alembic import op

revision = "0050_agent_activity"
down_revision = "0049_policy_supervisor"
branch_labels = None
depends_on = None
FUNCTION = "public.agent_activity(uuid,uuid,boolean,boolean)"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.agent_activity(sid uuid,org uuid,cases_on boolean,policies_on boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE viewer public.memberships%ROWTYPE; reports jsonb; contracts jsonb;
            advice jsonb; policies jsonb; stamp timestamptz:=statement_timestamp();
            today date:=(stamp AT TIME ZONE 'UTC')::date;
        BEGIN
            SELECT m.* INTO viewer FROM public.login_sessions s
            JOIN public.users u ON u.id=s.user_id
            JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
            WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND NOT m.suspended AND m.terminated_at IS NULL AND m.role IN ('hr','root_owner')
            FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope'
                IS DISTINCT FROM viewer.role::text THEN RETURN NULL; END IF;

            -- A report belongs to the named user AND their original membership.
            IF cases_on AND viewer.role='hr' AND EXISTS(SELECT FROM public.case_reviewers(org)
                WHERE mid=viewer.id AND uid=viewer.user_id) THEN
                SELECT jsonb_build_object('priority',count(*) FILTER(WHERE state='priority'),
                    'routine',count(*) FILTER(WHERE state='review')) INTO reports
                FROM public.confidential_cases WHERE organisation_id=org
                    AND recipient=viewer.id AND reviewer=viewer.user_id AND state IN ('priority','review');
            END IF;

            -- Count all visible routed reminders, including pages beyond the first 50.
            SELECT jsonb_strip_nulls(jsonb_build_object(
                'overdue',count(*) FILTER(WHERE r.ends_on<today),
                'upcoming',CASE WHEN viewer.role='hr' THEN count(*) FILTER(WHERE r.ends_on>=today) END
            )) INTO contracts FROM public.contract_reminders r
            JOIN public.memberships m ON m.organisation_id=org AND m.id=r.member_id
            JOIN public.users u ON u.id=m.user_id
            WHERE r.organisation_id=org AND r.stage<>'waiting'
                AND (viewer.role='hr' OR r.stage='overdue') AND m.role='employee'
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL;

            IF policies_on THEN
                advice:=public.policy_activity(sid,org);
                IF advice IS NOT NULL THEN
                    SELECT jsonb_build_object(
                        'owner',count(*) FILTER(WHERE advice->p.file_id::text->>'next'='owner'),
                        'security',count(*) FILTER(WHERE advice->p.file_id::text->>'next'='security'),
                        'blocked',count(*) FILTER(WHERE advice->p.file_id::text->>'next' IN ('dates','overlap','signer')),
                        'waiting',count(*) FILTER(WHERE NOT (advice ? p.file_id::text))
                    ) INTO policies FROM public.policy_versions p
                    WHERE p.organisation_id=org AND p.status='pending';
                END IF;
            END IF;
            RETURN jsonb_strip_nulls(jsonb_build_object('as_of',stamp,'reports',reports,
                'contracts',contracts,'policies',policies));
        END $$
    """)
    op.execute(
        f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO easehr_mfa")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {FUNCTION}")
