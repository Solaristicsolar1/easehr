"""Versioned groups of existing sites and dry-run checks for proposed locations."""

from alembic import op

revision = "0027_location_groups"
down_revision = "0026_attendance_setup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.location_group_events(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            code varchar(32) COLLATE "C" NOT NULL CHECK(code ~ '^[A-Z0-9][A-Z0-9_-]{0,31}$'),
            version integer NOT NULL, sites jsonb NOT NULL,
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,code,version))
    """)
    op.execute("ALTER TABLE public.location_group_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.location_group_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.location_groups(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; target text:=input->>'group'; rev integer; previous jsonb;
            items jsonb; versions jsonb; clean boolean;
        BEGIN
            IF step IS NULL OR step NOT IN ('open','preview','save','import') THEN RETURN NULL; END IF;
            IF step='save' THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT m.user_id INTO person FROM public.memberships m
                JOIN public.login_sessions s ON s.user_id=m.user_id JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND s.bound_pair AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes' AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND m.organisation_id=org
                AND m.role='root_owner' AND NOT m.suspended FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step='import' THEN
                SELECT jsonb_agg(jsonb_build_object('code',r->>'code','name',r->>'name','issue',CASE
                    WHEN r ? 'issue' THEN r->>'issue'
                    WHEN l.code IS NOT NULL THEN 'Code already in use'
                    WHEN r->>'parent_code'=r->>'code' THEN 'Cannot be its own parent'
                    WHEN r->>'parent_code' IS NOT NULL AND p.active IS NOT TRUE THEN 'Choose an existing active parent'
                    WHEN z.name IS NULL THEN 'Unknown database time zone'
                    END) ORDER BY n) INTO items
                FROM jsonb_array_elements(input->'rows') WITH ORDINALITY AS proposed(r,n)
                LEFT JOIN public.locations l ON l.organisation_id=org AND l.code=r->>'code'
                LEFT JOIN public.locations p ON p.organisation_id=org AND p.code=r->>'parent_code'
                LEFT JOIN (SELECT DISTINCT name FROM pg_catalog.pg_timezone_names) z ON z.name=r->>'zone';
                RETURN jsonb_build_object('rows',items);
            END IF;
            SELECT version,sites INTO rev,previous FROM public.location_group_events
                WHERE organisation_id=org AND code=target ORDER BY version DESC LIMIT 1;
            rev:=coalesce(rev,0);
            IF step='open' THEN
                RETURN jsonb_build_object('version',rev,'rows',coalesce(previous,'[]'::jsonb));
            END IF;
            IF rev IS DISTINCT FROM (input->>'version')::integer
                OR coalesce(jsonb_array_length(input->'codes'),0) NOT BETWEEN 1 AND 500 THEN RETURN NULL; END IF;
            WITH proposed AS (
                SELECT c,n,count(*) OVER(PARTITION BY c) AS copies
                FROM jsonb_array_elements_text(input->'codes') WITH ORDINALITY AS request(c,n)
            ), checked AS (
                SELECT c,n,l.name,l.version,CASE
                    WHEN copies>1 THEN 'Duplicate code'
                    WHEN l.code IS NULL THEN 'Unknown code'
                    WHEN NOT l.active THEN 'Closed site'
                    WHEN l.kind IN ('region','country') THEN 'Choose a physical site'
                    END AS issue
                FROM proposed LEFT JOIN public.locations l ON l.organisation_id=org AND l.code=c
            )
            SELECT jsonb_agg(jsonb_build_object('code',c,'name',name,'version',version,'issue',issue) ORDER BY n),
                jsonb_agg(version ORDER BY n),bool_and(issue IS NULL)
                INTO items,versions,clean FROM checked;
            IF step='save' THEN
                IF clean IS NOT TRUE OR versions IS DISTINCT FROM input->'versions' THEN RETURN NULL; END IF;
                rev:=rev+1;
                INSERT INTO public.location_group_events(organisation_id,code,version,sites,actor)
                    VALUES(org,target,rev,items,person);
            END IF;
            RETURN jsonb_build_object('version',rev,'rows',items);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.location_groups(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.location_groups(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve group history with a reviewed forward migration.")
