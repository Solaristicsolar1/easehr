"""Company-scoped roles and read-only directory access."""

from alembic import op

revision = "0012_company_access"
down_revision = "0011_lost_phone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.login_sessions ADD COLUMN bound_pair boolean NOT NULL DEFAULT false
        CHECK (NOT bound_pair OR method='passkey')
    """)
    op.execute("""
        CREATE TABLE public.memberships (
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES public.users(id),
            display_name varchar(100) NOT NULL CHECK(display_name ~ '[^[:space:]]'),
            role varchar(16) NOT NULL CHECK(role IN
                ('employee','manager','hr','admin','root_owner')),
            manager_id uuid CHECK(manager_id<>id),
            suspended boolean NOT NULL DEFAULT false,
            PRIMARY KEY(organisation_id,id),
            CONSTRAINT uq_memberships_organisation_id_user_id UNIQUE(organisation_id,user_id),
            FOREIGN KEY (organisation_id,manager_id)
                REFERENCES public.memberships(organisation_id,id)
        )
    """)
    op.execute("CREATE INDEX ix_memberships_user_id ON public.memberships(user_id)")
    op.execute("""
        CREATE UNIQUE INDEX one_root_owner ON public.memberships(organisation_id)
        WHERE role='root_owner'
    """)
    op.execute("""
        CREATE TABLE public.company_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            actor uuid NOT NULL, organisation_id uuid,
            action varchar(16) NOT NULL, allowed boolean NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT statement_timestamp()
        )
    """)
    op.execute("""
        REVOKE ALL ON public.memberships, public.company_events
        FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa
    """)
    op.execute("ALTER TABLE public.memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.company_events ENABLE ROW LEVEL SECURITY")
    # One query snapshot for both permission and returned rows. No tenant state
    # on pooled connections. NULL company selects only the actor's memberships.
    op.execute("""
        CREATE FUNCTION public.company_access(sid uuid, company uuid) RETURNS jsonb
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        WITH actor AS (
            SELECT s.user_id, s.bound_pair FROM public.login_sessions s
            JOIN public.users u ON u.id=s.user_id
            WHERE s.id=sid AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
              AND s.created_at > statement_timestamp()-interval '8 hours'
              AND s.last_seen > statement_timestamp()-interval '15 minutes'
        ), mine AS (
            SELECT m.*, o.name,
                CASE WHEN NOT a.bound_pair THEN 'self'
                     WHEN m.role='manager' THEN 'team'
                     WHEN m.role='hr' THEN 'directory'
                     WHEN m.role IN ('admin','root_owner') THEN 'roles'
                     ELSE 'self' END AS scope
            FROM actor a JOIN public.memberships m ON m.user_id=a.user_id
            JOIN public.organisations o ON o.id=m.organisation_id
            JOIN public.memberships owner ON owner.organisation_id=o.id
                AND owner.role='root_owner' AND NOT owner.suspended
            JOIN public.users ou ON ou.id=owner.user_id AND ou.disabled_at IS NULL
                AND ou.email_verified_at IS NOT NULL
            WHERE NOT m.suspended AND (company IS NULL OR m.organisation_id=company)
        ), audit AS (
            INSERT INTO public.company_events(actor,organisation_id,action,allowed)
            SELECT user_id, company, CASE WHEN company IS NULL THEN 'companies' ELSE 'directory' END,
                company IS NULL OR EXISTS (SELECT FROM mine) FROM actor
        )
        SELECT CASE
            WHEN NOT EXISTS (SELECT FROM actor) THEN NULL
            WHEN company IS NULL THEN jsonb_build_object('companies',COALESCE((
                SELECT jsonb_agg(jsonb_build_object('id',organisation_id,'name',name,
                    'role',role,'scope',scope) ORDER BY name,organisation_id) FROM mine
            ),'[]'::jsonb))
            WHEN NOT EXISTS (SELECT FROM mine) THEN NULL
            ELSE jsonb_build_object('members',COALESCE((
                SELECT jsonb_agg(entry ORDER BY label,mid) FROM (
                    SELECT t.display_name label,t.id mid,
                        jsonb_strip_nulls(jsonb_build_object('id',t.id,'name',t.display_name,
                        'role',CASE WHEN m.scope='roles' OR t.id=m.id THEN t.role END)) entry
                    FROM mine m JOIN public.memberships t ON t.organisation_id=m.organisation_id
                    JOIN public.users u ON u.id=t.user_id AND u.disabled_at IS NULL
                        AND u.email_verified_at IS NOT NULL
                    WHERE NOT t.suspended AND (t.id=m.id OR m.scope IN ('roles','directory')
                        OR (m.scope='team' AND t.manager_id=m.id))
                    ORDER BY t.display_name,t.id LIMIT 100
                ) visible
            ),'[]'::jsonb)) END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.company_access(uuid,uuid) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.company_access(uuid,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION public.company_access(uuid,uuid)")
    op.execute("DROP TABLE public.company_events, public.memberships")
    op.execute("ALTER TABLE public.login_sessions DROP COLUMN bound_pair")
