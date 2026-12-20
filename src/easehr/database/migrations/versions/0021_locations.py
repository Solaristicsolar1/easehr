"""Company location trees with versioned changes. No attendance enforcement."""

from alembic import op

revision = "0021_locations"
down_revision = "0020_leave"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.locations(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            code varchar(32) COLLATE "C" NOT NULL CHECK(code ~ '^[A-Z0-9][A-Z0-9_-]{0,31}$'),
            parent_code varchar(32) COLLATE "C", name varchar(120) NOT NULL CHECK(btrim(name)<>''),
            kind varchar(20) NOT NULL CHECK(kind IN ('country','region','headquarters','branch',
                'warehouse','customer','project','other')),
            zone varchar(64) NOT NULL, address varchar(240) NOT NULL,
            active boolean NOT NULL DEFAULT true, version integer NOT NULL DEFAULT 1,
            PRIMARY KEY(organisation_id,code),
            FOREIGN KEY(organisation_id,parent_code) REFERENCES public.locations(organisation_id,code),
            CHECK(parent_code<>code))
    """)
    op.execute(
        "CREATE INDEX location_children ON public.locations(organisation_id,parent_code,code)"
    )
    op.execute("""
        CREATE TABLE public.location_events(
            organisation_id uuid NOT NULL, code varchar(32) COLLATE "C" NOT NULL,
            version integer NOT NULL, actor uuid NOT NULL, action varchar(10) NOT NULL,
            snapshot jsonb NOT NULL, occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,code,version),
            FOREIGN KEY(organisation_id,code) REFERENCES public.locations(organisation_id,code))
    """)
    op.execute("ALTER TABLE public.locations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.location_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.locations,public.location_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.manage_locations(sid uuid, org uuid, step text, input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; item public.locations%ROWTYPE; target text:=input->>'code';
            parent text:=input->>'parent_code'; term text:=coalesce(input->>'search','');
            expected integer:=(input->>'version')::integer;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','history','create','edit','close','reopen')
                THEN RETURN NULL; END IF;
            -- Order all structural edits within a company before walking the parent chain.
            IF step NOT IN ('list','history') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
                IF NOT FOUND THEN RETURN NULL; END IF;
            END IF;
            SELECT m.user_id INTO person FROM public.memberships m
                JOIN public.login_sessions s ON s.user_id=m.user_id JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND s.bound_pair AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes' AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND m.organisation_id=org
                AND m.role='root_owner' AND NOT m.suspended FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step='list' THEN
                RETURN jsonb_build_object('locations',coalesce((
                    SELECT jsonb_agg(to_jsonb(page)-'organisation_id' ORDER BY page.code) FROM (
                        SELECT l.* FROM public.locations l WHERE l.organisation_id=org
                            AND (input->>'after' IS NULL OR l.code>input->>'after')
                            AND (input->>'children_only' IS DISTINCT FROM 'true'
                                OR l.parent_code IS NOT DISTINCT FROM parent)
                            AND (term='' OR strpos(lower(l.name),lower(term))>0 OR strpos(l.code,upper(term))>0)
                        ORDER BY l.code LIMIT 50
                    ) page),'[]'::jsonb));
            END IF;
            IF step='history' THEN
                RETURN jsonb_build_object('events',coalesce((
                    SELECT jsonb_agg(to_jsonb(page) ORDER BY page.version DESC) FROM (
                        SELECT version,actor,action,snapshot,occurred_at FROM public.location_events
                        WHERE organisation_id=org AND code=target
                        AND (input->>'before' IS NULL OR version<(input->>'before')::integer)
                        ORDER BY version DESC LIMIT 50
                    ) page),'[]'::jsonb));
            END IF;
            IF step<>'create' THEN
                SELECT * INTO item FROM public.locations WHERE organisation_id=org AND code=target
                    AND version=expected FOR UPDATE;
                IF NOT FOUND OR (step='reopen' AND item.active)
                    OR (step IN ('edit','close') AND NOT item.active) THEN RETURN NULL; END IF;
            END IF;
            IF step IN ('create','edit') THEN
                IF NOT EXISTS(SELECT FROM pg_catalog.pg_timezone_names WHERE name=input->>'zone')
                    THEN RETURN NULL; END IF;
                IF parent IS NOT NULL THEN
                    IF NOT EXISTS(SELECT FROM public.locations WHERE organisation_id=org AND code=parent AND active)
                        THEN RETURN NULL; END IF;
                    IF EXISTS(
                        WITH RECURSIVE chain AS (
                            SELECT code,parent_code FROM public.locations WHERE organisation_id=org AND code=parent
                            UNION
                            SELECT l.code,l.parent_code FROM public.locations l JOIN chain c ON l.code=c.parent_code
                                WHERE l.organisation_id=org
                        ) SELECT FROM chain WHERE code=target
                    ) THEN RETURN NULL; END IF;
                END IF;
            END IF;
            IF step='create' THEN
                INSERT INTO public.locations(organisation_id,code,parent_code,name,kind,zone,address)
                VALUES(org,target,parent,input->>'name',input->>'kind',input->>'zone',input->>'address')
                ON CONFLICT DO NOTHING RETURNING * INTO item;
            ELSIF step='edit' THEN
                UPDATE public.locations SET name=input->>'name',kind=input->>'kind',zone=input->>'zone',
                    address=input->>'address',parent_code=parent,version=version+1
                    WHERE organisation_id=org AND code=target RETURNING * INTO item;
            ELSE
                IF step='close' AND EXISTS(SELECT FROM public.locations WHERE organisation_id=org
                    AND parent_code=target AND active) THEN RETURN NULL; END IF;
                IF step='reopen' AND item.parent_code IS NOT NULL AND NOT EXISTS(
                    SELECT FROM public.locations WHERE organisation_id=org AND code=item.parent_code AND active)
                    THEN RETURN NULL; END IF;
                UPDATE public.locations SET active=(step='reopen'),version=version+1
                    WHERE organisation_id=org AND code=target RETURNING * INTO item;
            END IF;
            IF NOT FOUND THEN RETURN NULL; END IF;
            INSERT INTO public.location_events(organisation_id,code,version,actor,action,snapshot)
                VALUES(org,item.code,item.version,person,step,to_jsonb(item)-'organisation_id');
            RETURN to_jsonb(item)-'organisation_id';
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.manage_locations(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.manage_locations(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve location history. Use a reviewed forward migration.")
