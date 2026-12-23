"""Explicit site permissions independent of location groups and timekeeping."""

from alembic import op

revision = "0028_site_access"
down_revision = "0027_location_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE public.memberships ADD site_epoch uuid NOT NULL DEFAULT gen_random_uuid()"
    )
    op.execute("""
        CREATE FUNCTION public.rotate_site_epoch() RETURNS trigger LANGUAGE plpgsql
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF (OLD.role,OLD.suspended,OLD.terminated_at,OLD.user_id,OLD.employment_version,OLD.manager_id)
                IS DISTINCT FROM
                (NEW.role,NEW.suspended,NEW.terminated_at,NEW.user_id,NEW.employment_version,NEW.manager_id)
                THEN NEW.site_epoch:=gen_random_uuid(); END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.rotate_site_epoch() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER rotate_site_epoch BEFORE UPDATE ON public.memberships
        FOR EACH ROW EXECUTE FUNCTION public.rotate_site_epoch()
    """)
    op.execute("""
        CREATE TABLE public.site_access_events(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, code varchar(32) COLLATE "C" NOT NULL,
            version integer NOT NULL, site_version integer NOT NULL, epoch uuid NOT NULL,
            until_date date, actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,code,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            FOREIGN KEY(organisation_id,code,site_version) REFERENCES public.location_events(organisation_id,code,version))
    """)
    op.execute("ALTER TABLE public.site_access_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.site_access_events FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.site_access(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; subject public.memberships%ROWTYPE;
            target uuid:=(input->>'member_id')::uuid; site public.locations%ROWTYPE;
            prior public.site_access_events%ROWTYPE; rev integer; result jsonb; editing boolean;
            expiry date:=(input->>'until')::date; today date;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','check','grant','revoke') THEN RETURN NULL; END IF;
            IF step IN ('grant','revoke') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id JOIN public.memberships m ON m.user_id=u.id
                WHERE s.id=sid AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND m.organisation_id=org AND NOT m.suspended AND m.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND (m.role='employee' OR (s.bound_pair AND m.role IN ('root_owner','manager','hr')))
                FOR SHARE OF m,u;
            IF NOT FOUND OR NOT EXISTS(SELECT FROM public.memberships o JOIN public.users u ON u.id=o.user_id
                WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended AND o.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL) THEN RETURN NULL; END IF;
            editing:=viewer.role IN ('root_owner','hr');
            IF target IS NULL AND NOT editing THEN target:=viewer.id; END IF;
            SELECT m.* INTO subject FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.id=target AND NOT m.suspended AND m.terminated_at IS NULL
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL AND (
                    (viewer.role='root_owner' AND m.role='manager') OR
                    (viewer.role='hr' AND m.role='employee') OR
                    (viewer.role='manager' AND m.manager_id=viewer.id AND m.role='employee') OR
                    (NOT editing AND m.id=viewer.id)) FOR SHARE OF m,u;
            IF NOT FOUND OR (NOT editing AND step<>'list') THEN RETURN NULL; END IF;
            today:=(clock_timestamp() AT TIME ZONE 'UTC')::date;
            IF step<>'list' THEN
                SELECT * INTO site FROM public.locations WHERE organisation_id=org AND code=input->>'site'
                    AND active AND kind NOT IN ('region','country');
                IF NOT FOUND THEN RETURN NULL; END IF;
                SELECT * INTO prior FROM public.site_access_events
                    WHERE organisation_id=org AND member_id=target AND code=site.code ORDER BY version DESC LIMIT 1;
                rev:=coalesce(prior.version,0);
                IF step='check' THEN
                    RETURN jsonb_build_object('site',site.code,'name',site.name,'site_version',site.version,
                        'version',rev,'epoch',subject.site_epoch,'today',today);
                END IF;
                IF rev IS DISTINCT FROM (input->>'version')::integer
                    OR site.version IS DISTINCT FROM (input->>'site_version')::integer
                    OR subject.site_epoch IS DISTINCT FROM (input->>'epoch')::uuid THEN RETURN NULL; END IF;
                IF step='grant' THEN
                    IF expiry IS NULL OR expiry<today OR expiry>today+364 THEN RETURN NULL; END IF;
                ELSE
                    IF prior.epoch IS DISTINCT FROM subject.site_epoch OR prior.site_version<>site.version
                        OR prior.until_date IS NULL OR prior.until_date<today THEN RETURN NULL; END IF;
                    expiry:=NULL;
                END IF;
                INSERT INTO public.site_access_events(organisation_id,member_id,code,version,site_version,epoch,until_date,actor)
                    VALUES(org,target,site.code,rev+1,site.version,subject.site_epoch,expiry,viewer.user_id);
            END IF;
            -- Choose the newest event before checking expiry, so old grants cannot return.
            WITH latest AS (
                SELECT DISTINCT ON (member_id,code) * FROM public.site_access_events
                WHERE organisation_id=org AND member_id IN (target,viewer.id)
                ORDER BY member_id,code,version DESC
            ), active AS (
                SELECT e.*,l.name FROM latest e JOIN public.locations l
                    ON l.organisation_id=org AND l.code=e.code AND l.active AND l.version=e.site_version
                JOIN public.memberships m ON m.organisation_id=org AND m.id=e.member_id AND m.site_epoch=e.epoch
                WHERE e.until_date>=today
            )
            SELECT coalesce(jsonb_agg(jsonb_build_object('site',a.code,'name',a.name,
                'until',CASE WHEN viewer.role='manager' THEN least(a.until_date,v.until_date)
                    ELSE a.until_date END) ||
                CASE WHEN editing THEN jsonb_build_object('version',a.version,'site_version',a.site_version,
                    'epoch',a.epoch) ELSE '{}'::jsonb END ORDER BY a.code),'[]'::jsonb)
                INTO result FROM active a LEFT JOIN active v ON v.member_id=viewer.id AND v.code=a.code
                WHERE a.member_id=target AND (viewer.role<>'manager' OR v.member_id IS NOT NULL);
            RETURN jsonb_build_object('sites',result);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.site_access(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.site_access(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve permission history with a reviewed forward migration.")
