"""Company-specific circular boundaries for fictional location simulations."""

from alembic import op

revision = "0029_geofences"
down_revision = "0028_site_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.geofence_events(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            version integer NOT NULL, code varchar(32) COLLATE "C", site_version integer,
            enabled boolean NOT NULL, radius integer CHECK(radius BETWEEN 10 AND 5000),
            accuracy integer CHECK(accuracy BETWEEN 1 AND 250),
            latitude double precision CHECK(latitude BETWEEN -90 AND 90),
            longitude double precision CHECK(longitude BETWEEN -180 AND 180),
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,version),
            FOREIGN KEY(organisation_id,code,site_version) REFERENCES public.location_events(organisation_id,code,version),
            CHECK((code IS NULL)=(site_version IS NULL)),
            CHECK(code IS NOT NULL OR (radius IS NOT NULL AND accuracy IS NOT NULL)),
            CHECK((latitude IS NOT NULL)=(code IS NOT NULL AND enabled)),
            CHECK((longitude IS NOT NULL)=(latitude IS NOT NULL)))
    """)
    op.execute("ALTER TABLE public.geofence_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.geofence_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.geofence_setup(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; rev integer; target text:=input->>'site'; site public.locations%ROWTYPE;
            defaults jsonb; boundaries jsonb; selected jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('view','defaults','boundary','remove') THEN RETURN NULL; END IF;
            IF step<>'view' THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT m.user_id INTO person FROM public.memberships m
                JOIN public.login_sessions s ON s.user_id=m.user_id JOIN public.users u ON u.id=s.user_id
                WHERE s.id=sid AND s.bound_pair AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes' AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL AND m.organisation_id=org
                AND m.role='root_owner' AND NOT m.suspended AND m.terminated_at IS NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT coalesce(max(version),0) INTO rev FROM public.geofence_events WHERE organisation_id=org;
            IF target IS NOT NULL THEN
                SELECT * INTO site FROM public.locations WHERE organisation_id=org AND code=target
                    AND active AND kind NOT IN ('country','region');
                IF NOT FOUND THEN RETURN NULL; END IF;
                selected:=jsonb_build_object('code',site.code,'name',site.name,'version',site.version);
            END IF;
            IF step<>'view' THEN
                IF rev IS DISTINCT FROM (input->>'version')::integer THEN RETURN NULL; END IF;
                IF step='defaults' THEN
                    IF target IS NOT NULL THEN RETURN NULL; END IF;
                ELSIF target IS NULL OR site.version IS DISTINCT FROM (input->>'site_version')::integer
                    THEN RETURN NULL;
                END IF;
                rev:=rev+1;
                INSERT INTO public.geofence_events(organisation_id,version,code,site_version,enabled,
                    radius,accuracy,latitude,longitude,actor)
                    VALUES(org,rev,target,site.version,
                        CASE WHEN step='defaults' THEN (input->>'enabled')::boolean ELSE step='boundary' END,
                        (input->>'radius')::integer,(input->>'accuracy')::integer,
                        (input->>'latitude')::double precision,(input->>'longitude')::double precision,person);
            END IF;
            SELECT jsonb_build_object('enabled',enabled,'radius',radius,'accuracy',accuracy) INTO defaults
                FROM public.geofence_events WHERE organisation_id=org AND code IS NULL AND version<=rev
                ORDER BY version DESC LIMIT 1;
            WITH latest AS (
                SELECT DISTINCT ON(code) * FROM public.geofence_events
                WHERE organisation_id=org AND code IS NOT NULL AND version<=rev ORDER BY code,version DESC
            )
            SELECT coalesce(jsonb_agg(jsonb_build_object('code',e.code,'name',l.name,
                'latitude',e.latitude,'longitude',e.longitude,'radius',e.radius,'accuracy',e.accuracy)
                ORDER BY e.code),'[]'::jsonb) INTO boundaries
                FROM latest e JOIN public.locations l ON l.organisation_id=org AND l.code=e.code
                AND l.active AND l.version=e.site_version WHERE e.enabled;
            RETURN jsonb_build_object('version',rev,'selected',selected,'sites',boundaries,
                'defaults',coalesce(defaults,'{"enabled": false,"radius": 100,"accuracy": 30}'::jsonb));
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.geofence_setup(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.geofence_setup(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Preserve configuration history with a reviewed forward migration."
    )
