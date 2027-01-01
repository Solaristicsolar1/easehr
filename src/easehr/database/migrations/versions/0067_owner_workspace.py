"""Owner dashboard and position creation with verified MFA."""

from alembic import op

revision = "0067_owner_workspace"
down_revision = "0066_personal_companies"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE FUNCTION public.owner_workspace(sid uuid, org uuid, dept text, job text)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    DECLARE actor uuid; added uuid; stamp timestamptz;
    BEGIN
        IF dept IS NOT NULL OR job IS NOT NULL THEN
            PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
        END IF;
        stamp := clock_timestamp();
        SELECT s.user_id INTO actor FROM public.login_sessions s
            JOIN public.users u ON u.id=s.user_id
            JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
            WHERE s.id=sid AND s.method IN ('totp','passkey')
              AND s.created_at>stamp-interval '8 hours' AND s.last_seen>stamp-interval '15 minutes'
              AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
              AND m.role='root_owner' AND NOT m.suspended AND m.terminated_at IS NULL
            FOR SHARE OF m,u,s;
        IF NOT FOUND THEN RETURN NULL; END IF;
        IF dept IS NOT NULL OR job IS NOT NULL THEN
            IF dept IS NULL OR job IS NULL OR length(btrim(dept)) NOT BETWEEN 1 AND 80
                OR length(btrim(job)) NOT BETWEEN 1 AND 100
                OR NOT public.take_verification_slot(sha256(convert_to('positions:'||org::text,'UTF8')),30,interval '1 hour')
                THEN RETURN NULL; END IF;
            INSERT INTO public.positions(organisation_id,department,title)
                VALUES(org,btrim(dept),btrim(job)) ON CONFLICT DO NOTHING RETURNING id INTO added;
            INSERT INTO public.company_events(actor,organisation_id,action,allowed)
                VALUES(actor,org,'add_position',added IS NOT NULL);
        END IF;
        RETURN jsonb_build_object(
            'added',added IS NOT NULL,
            'people',(SELECT count(*) FROM public.memberships m WHERE m.organisation_id=org
                AND NOT m.suspended AND m.terminated_at IS NULL),
            'invites',(SELECT count(*) FROM public.invitations i WHERE i.organisation_id=org
                AND i.state IN ('requested','sent') AND i.expires_at>stamp),
            'locations',(SELECT count(*) FROM public.locations l WHERE l.organisation_id=org AND l.active),
            'vacancies',(SELECT count(DISTINCT v.vacancy_id) FROM public.vacancy_versions v
                WHERE v.organisation_id=org AND v.status='pending'),
            'positions',(SELECT count(*) FROM public.positions p WHERE p.organisation_id=org AND p.active),
            'roles',coalesce((SELECT jsonb_agg(x) FROM (
                SELECT department,title FROM public.positions WHERE organisation_id=org AND active
                ORDER BY department,title LIMIT 10) x),'[]'::jsonb));
    END $$;
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.owner_workspace(uuid,uuid,text,text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.owner_workspace(uuid,uuid,text,text) TO easehr_mfa"
    )


def downgrade():
    op.execute("DROP FUNCTION public.owner_workspace(uuid,uuid,text,text)")
