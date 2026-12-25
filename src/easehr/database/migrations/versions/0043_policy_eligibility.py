"""Match approved policies to current worker records before read or retrieval."""

from alembic import op

revision = "0043_policy_eligibility"
down_revision = "0042_policy_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.policy_versions ADD COLUMN audience jsonb NOT NULL DEFAULT '{}'::jsonb
    """)
    op.execute("""
        CREATE TABLE public.policy_profiles(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, version integer NOT NULL,
            epoch uuid NOT NULL, actor uuid NOT NULL, facts jsonb NOT NULL, site_version integer,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,member_id,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.policy_profiles ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.policy_profiles FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.policy_facts(org uuid, who uuid) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_strip_nulls(jsonb_build_object(
                'department',p.department,'term',a.term,'relationship',a.relationship,
                'site',l.code,'arrangement',h.facts->>'arrangement',
                'country',h.facts->>'country','jurisdiction',h.facts->>'jurisdiction'))
            FROM public.memberships m
            LEFT JOIN public.positions p ON p.organisation_id=org AND p.id=m.position_id AND p.active
            LEFT JOIN LATERAL (SELECT * FROM public.worker_agreements
                WHERE organisation_id=org AND member_id=who
                AND starts_on<=(statement_timestamp() AT TIME ZONE 'UTC')::date
                ORDER BY version DESC LIMIT 1) a
                ON a.ends_on IS NULL OR a.ends_on>=(statement_timestamp() AT TIME ZONE 'UTC')::date
            LEFT JOIN LATERAL (SELECT * FROM public.policy_profiles WHERE organisation_id=org
                AND member_id=who ORDER BY version DESC LIMIT 1) h ON h.epoch=m.site_epoch
            LEFT JOIN public.locations l ON l.organisation_id=org AND l.code=h.facts->>'site'
                AND l.active AND l.version=h.site_version
            WHERE m.organisation_id=org AND m.id=who AND NOT m.suspended AND m.terminated_at IS NULL
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.policy_facts(uuid,uuid) FROM PUBLIC")
    # Reserve the original expiry while a replacement can still be cancelled.
    op.execute("""
        CREATE FUNCTION public.policy_conflict(candidate public.policy_versions, stamp timestamptz)
        RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS(SELECT FROM public.policy_versions other
                WHERE other.organisation_id=candidate.organisation_id
                AND other.policy_id<>candidate.policy_id
                AND other.audience->>'topic'=candidate.audience->>'topic'
                AND public.policy_state(other,stamp) IN ('approved','scheduled')
                AND coalesce(other.expires_on,'infinity')>coalesce(candidate.starts_on,(stamp AT TIME ZONE 'UTC')::date)
                AND coalesce(candidate.expires_on,'infinity')>coalesce(other.starts_on,(stamp AT TIME ZONE 'UTC')::date)
                AND NOT EXISTS(SELECT FROM jsonb_each_text(candidate.audience) rule
                    WHERE other.audience->>rule.key<>rule.value))
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.policy_conflict(public.policy_versions,timestamptz) FROM PUBLIC"
    )
    op.execute(
        "DROP FUNCTION public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea,date,date,integer)"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION public.file_access(sid uuid, org uuid, operation text, rev integer,
            policies_on boolean, search_on boolean, cvs_on boolean, photos_on boolean,
            directory_on boolean, category text, asset uuid, application uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; rules public.file_rules%ROWTYPE;
            item public.file_scopes%ROWTYPE;
        BEGIN
            IF operation IS NULL OR operation NOT IN ('view','configure','read','retrieve')
                THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND NOT m.suspended AND m.terminated_at IS NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner'
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF operation='configure' THEN
                IF viewer.role<>'root_owner' THEN RETURN NULL; END IF;
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT * INTO rules FROM public.file_rules WHERE organisation_id=org
                ORDER BY version DESC LIMIT 1;
            IF operation IN ('view','configure') THEN
                IF viewer.role<>'root_owner' THEN RETURN NULL; END IF;
                IF operation='configure' THEN
                    IF rev IS DISTINCT FROM coalesce(rules.version,0) OR rev>=2147483647
                        OR policies_on IS NULL OR search_on IS NULL OR cvs_on IS NULL
                        OR photos_on IS NULL OR directory_on IS NULL
                        OR (search_on AND NOT policies_on) OR (directory_on AND NOT photos_on)
                        THEN RETURN NULL; END IF;
                    INSERT INTO public.file_rules(organisation_id,version,actor,policies,
                        policy_search,cvs,photos,directory_photos)
                    VALUES(org,rev+1,viewer.id,policies_on,search_on,cvs_on,photos_on,directory_on)
                    RETURNING * INTO rules;
                END IF;
                RETURN jsonb_build_object('version',coalesce(rules.version,0),
                    'policies',coalesce(rules.policies,false),'policy_search',coalesce(rules.policy_search,false),
                    'cvs',coalesce(rules.cvs,false),'photos',coalesce(rules.photos,false),
                    'directory_photos',coalesce(rules.directory_photos,false));
            END IF;
            IF rules.version IS NULL OR category IS NULL OR
                (operation='retrieve' AND (category<>'policy' OR NOT rules.policy_search))
                THEN RETURN NULL; END IF;
            SELECT * INTO item FROM public.file_scopes
                WHERE organisation_id=org AND file_id=asset AND kind=category
                AND application_id IS NOT DISTINCT FROM application
                AND approved_at<=clock_timestamp() AND revoked_at IS NULL
                AND expires_at>clock_timestamp() FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF category='policy' AND rules.policies AND
                NOT EXISTS (SELECT FROM public.policy_versions v
                    WHERE v.organisation_id=org AND v.file_id=asset
                    AND (public.policy_facts(org,viewer.id) @> (v.audience-'topic')) IS NOT TRUE)
                AND (item.audience='company' OR viewer.role='hr') THEN
                RETURN jsonb_build_object('allowed',true);
            ELSIF category='cv' AND rules.cvs AND viewer.role='hr'
                AND item.member_id=viewer.id AND item.member_epoch=viewer.site_epoch THEN
                RETURN jsonb_build_object('allowed',true);
            ELSIF category='photo' AND rules.photos AND
                (item.member_id=viewer.id OR (rules.directory_photos AND item.audience='directory')) THEN
                PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.id=item.member_id AND m.site_epoch=item.member_epoch
                    AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                    AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                IF FOUND THEN RETURN jsonb_build_object('allowed',true); END IF;
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.company_policies(sid uuid, org uuid, step text, series uuid,
            revision integer, asset uuid, payload bytea, begins date, ends date, source_rev integer, filters jsonb, expected_epoch uuid) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; target public.policy_versions%ROWTYPE;
            subject public.memberships%ROWTYPE; previous public.policy_profiles%ROWTYPE; site_rev integer;
            activation timestamptz; today date; manager boolean; stamp timestamptz; rows_json jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('profile','assign','list','history','submit','approve','return','withdraw','cancel')
                THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes'
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND NOT m.suspended AND m.terminated_at IS NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner'
                AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL
                AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN NULL; END IF;
            manager:=viewer.role IN ('hr','root_owner');
            IF step IN ('list','history','profile') THEN
                PERFORM FROM public.organisations WHERE id=org FOR SHARE;
            ELSE
                IF NOT manager OR series IS NULL OR (asset IS NULL AND step<>'assign') OR revision IS NULL THEN RETURN NULL; END IF;
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            IF (SELECT policies FROM public.file_rules WHERE organisation_id=org
                    ORDER BY version DESC LIMIT 1) IS NOT TRUE THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            today:=(stamp AT TIME ZONE 'UTC')::date;
            IF step IN ('profile','assign') THEN
                IF viewer.role<>'hr' THEN RETURN NULL; END IF;
                SELECT m.* INTO subject FROM public.memberships m WHERE m.organisation_id=org
                    AND m.id=series AND m.role='employee' AND NOT m.suspended
                    AND m.terminated_at IS NULL FOR SHARE;
                IF NOT FOUND THEN RETURN NULL; END IF;
                SELECT * INTO previous FROM public.policy_profiles WHERE organisation_id=org
                    AND member_id=series ORDER BY version DESC LIMIT 1;
                IF step='assign' THEN
                    IF revision IS DISTINCT FROM coalesce(previous.version,0)
                        OR expected_epoch IS DISTINCT FROM subject.site_epoch
                        OR filters IS NULL OR jsonb_typeof(filters)<>'object'
                        OR filters-ARRAY['country','jurisdiction','site','arrangement']<>'{}'::jsonb
                        OR (filters ? 'jurisdiction' AND NOT filters ? 'country')
                        THEN RETURN NULL; END IF;
                    IF filters ? 'site' THEN
                        SELECT version INTO site_rev FROM public.locations WHERE organisation_id=org
                            AND code=filters->>'site' AND active AND kind NOT IN ('country','region') FOR SHARE;
                        IF NOT FOUND THEN RETURN NULL; END IF;
                    END IF;
                    INSERT INTO public.policy_profiles(organisation_id,member_id,version,epoch,actor,facts,site_version)
                        VALUES(org,series,revision+1,subject.site_epoch,viewer.id,filters,site_rev)
                        RETURNING * INTO previous;
                END IF;
                RETURN jsonb_build_object('version',coalesce(previous.version,0),
                    'epoch',subject.site_epoch,
                    'facts',public.policy_facts(org,series)-ARRAY['department','relationship','term']);
            ELSIF step='submit' THEN
                IF filters IS NULL OR jsonb_typeof(filters)<>'object'
                    OR filters-ARRAY['topic','country','jurisdiction','site','arrangement','department','relationship','term']<>'{}'::jsonb
                    OR (filters ? 'jurisdiction' AND NOT filters ? 'country')
                    OR (filters ? 'site' AND NOT EXISTS(SELECT FROM public.locations
                        WHERE organisation_id=org AND code=filters->>'site' AND active AND kind NOT IN ('country','region')))
                    OR (filters ? 'department' AND NOT EXISTS(SELECT FROM public.positions
                        WHERE organisation_id=org AND department=filters->>'department' AND active))
                    THEN RETURN NULL; END IF;
                IF begins<today OR ends<=coalesce(begins,today)
                    OR (source_rev IS NOT NULL AND NOT EXISTS(
                        SELECT FROM public.policy_versions p WHERE p.organisation_id=org
                        AND p.policy_id=series AND p.version=source_rev AND p.audience=filters AND source_rev<revision
                        AND public.policy_state(p,stamp) IN ('superseded','withdrawn','expired')))
                    THEN RETURN NULL; END IF;
                IF viewer.role<>'hr' OR payload IS NULL OR revision NOT BETWEEN 1 AND 50
                    OR revision<>(SELECT coalesce(max(version),0)+1 FROM public.policy_versions
                        WHERE organisation_id=org AND policy_id=series)
                    OR EXISTS(SELECT FROM public.policy_versions p WHERE p.organisation_id=org
                        AND p.policy_id=series AND public.policy_state(p,stamp) IN ('pending','scheduled'))
                    OR (revision=1 AND (SELECT count(*) FROM public.policy_versions
                        WHERE organisation_id=org AND version=1)>=30)
                    THEN RETURN NULL; END IF;
                INSERT INTO public.policy_versions(organisation_id,policy_id,version,file_id,sealed,author,status,starts_on,expires_on,restored_from,audience)
                    VALUES(org,series,revision,asset,payload,viewer.user_id,'pending',begins,ends,source_rev,filters);
            ELSIF step IN ('approve','return','withdraw','cancel') THEN
                SELECT * INTO target FROM public.policy_versions WHERE organisation_id=org
                    AND policy_id=series AND version=revision AND file_id=asset FOR UPDATE;
                IF NOT FOUND OR viewer.role<>'root_owner' THEN RETURN NULL; END IF;
                IF step IN ('withdraw','cancel') THEN
                    IF step='cancel' THEN
                        IF public.policy_state(target,stamp)<>'scheduled' THEN RETURN NULL; END IF;
                        -- Restore the predecessor's own deadline only while it is still current.
                        activation:=target.starts_on::timestamp AT TIME ZONE 'UTC';
                        UPDATE public.file_scopes f SET expires_at=coalesce(
                            p.expires_on::timestamp AT TIME ZONE 'UTC','infinity')
                            FROM public.policy_versions p WHERE p.organisation_id=org
                            AND p.policy_id=series AND p.replaced_at=activation
                            AND public.policy_state(p,stamp)='approved'
                            AND f.organisation_id=org AND f.file_id=p.file_id
                            AND f.revoked_at IS NULL AND f.expires_at=activation;
                        UPDATE public.policy_versions SET replaced_at=NULL
                            WHERE organisation_id=org AND policy_id=series AND replaced_at=activation;
                    ELSIF public.policy_state(target,stamp)<>'approved' THEN RETURN NULL;
                    END IF;
                    UPDATE public.file_scopes SET revoked_at=stamp WHERE organisation_id=org AND file_id=asset;
                    UPDATE public.policy_versions SET status='withdrawn',withdrawn_by=viewer.user_id,
                        withdrawn_at=stamp WHERE file_id=asset;
                ELSE
                    IF target.status<>'pending' OR target.author=viewer.user_id THEN RETURN NULL; END IF;
                    IF step='approve' THEN
                        IF public.policy_conflict(target,stamp) OR target.starts_on<today OR target.expires_on<=today THEN RETURN NULL; END IF;
                        activation:=greatest(stamp,target.starts_on::timestamp AT TIME ZONE 'UTC');
                        -- Both read and retrieval gates enforce the same half-open window.
                        UPDATE public.file_scopes f SET expires_at=least(f.expires_at,activation)
                            FROM public.policy_versions p WHERE p.organisation_id=org
                            AND p.policy_id=series AND public.policy_state(p,stamp)='approved'
                            AND f.organisation_id=org AND f.file_id=p.file_id;
                        UPDATE public.policy_versions p SET replaced_at=activation
                            WHERE p.organisation_id=org AND p.policy_id=series
                            AND public.policy_state(p,stamp)='approved'
                            AND (p.expires_on IS NULL OR p.expires_on::timestamp AT TIME ZONE 'UTC'>activation);
                        INSERT INTO public.file_scopes(organisation_id,file_id,kind,audience,approved_at,expires_at)
                            VALUES(org,asset,'policy','company',activation,
                                coalesce(target.expires_on::timestamp AT TIME ZONE 'UTC','infinity'));
                    END IF;
                    UPDATE public.policy_versions SET status=CASE WHEN step='approve' THEN 'approved' ELSE 'returned' END,
                        reviewer=viewer.user_id,decided_at=stamp WHERE file_id=asset;
                END IF;
            ELSIF step='history' AND (NOT manager OR series IS NULL) THEN RETURN NULL;
            END IF;
            SELECT jsonb_agg(jsonb_build_object('policy_id',p.policy_id,'version',p.version,
                'file_id',p.file_id,'status',public.policy_state(p,stamp),
                'starts_on',p.starts_on,'expires_on',p.expires_on,'restored_from',p.restored_from,
                'audience',p.audience,'conflict',CASE WHEN p.status='pending' THEN public.policy_conflict(p,stamp) ELSE false END,
                'replaced_at',p.replaced_at,'sealed',encode(p.sealed,'base64'),
                'submitted_at',p.submitted_at,'decided_at',p.decided_at,'withdrawn_at',p.withdrawn_at)
                ORDER BY p.submitted_at DESC,p.version DESC) INTO rows_json
            FROM public.policy_versions p WHERE p.organisation_id=org AND
                CASE WHEN step<>'list' THEN p.policy_id=series
                     WHEN manager THEN p.version=(SELECT max(v.version) FROM public.policy_versions v
                        WHERE v.organisation_id=org AND v.policy_id=p.policy_id)
                     ELSE public.policy_state(p,stamp)='approved' AND public.file_access(sid,org,'read',NULL,NULL,NULL,
                        NULL,NULL,NULL,'policy',p.file_id,NULL) IS NOT NULL END;
            RETURN jsonb_build_object('items',coalesce(rows_json,'[]'::jsonb));
        END $$
    """)
    fn = "public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea,date,date,integer,jsonb,uuid)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve policy versions and review history.")
