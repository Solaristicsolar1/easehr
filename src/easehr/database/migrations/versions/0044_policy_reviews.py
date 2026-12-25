"""Independent policy review and time-limited emergency decisions."""

from alembic import op

revision = "0044_policy_reviews"
down_revision = "0043_policy_eligibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.policy_workflows(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            version integer NOT NULL, route text NOT NULL CHECK(route IN ('owner','security','urgent')),
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,version))
    """)
    op.execute("ALTER TABLE public.policy_workflows ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.policy_workflows FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        ALTER TABLE public.policy_versions
            ADD COLUMN review_route text NOT NULL DEFAULT 'owner' CHECK(review_route IN ('owner','security','urgent')),
            ADD COLUMN endorsed_by uuid,
            ADD COLUMN endorsed_at timestamptz,
            ADD COLUMN endorsed_epoch uuid,
            ADD COLUMN emergency_reason text,
            ADD COLUMN incident text,
            ADD CHECK(endorsed_by<>author AND (status='returned' OR endorsed_by<>reviewer)),
            ADD CHECK((endorsed_by IS NULL)=(endorsed_at IS NULL) AND (endorsed_by IS NULL)=(endorsed_epoch IS NULL)),
            ADD CHECK((emergency_reason IS NULL)=(incident IS NULL))
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION public.company_policies(sid uuid, org uuid, step text, series uuid,
            revision integer, asset uuid, payload bytea, begins date, ends date, source_rev integer, filters jsonb, expected_epoch uuid) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            flow public.policy_workflows%ROWTYPE; officer boolean;
            viewer public.memberships%ROWTYPE; target public.policy_versions%ROWTYPE;
            subject public.memberships%ROWTYPE; previous public.policy_profiles%ROWTYPE; site_rev integer;
            activation timestamptz; today date; manager boolean; stamp timestamptz; rows_json jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('workflow','queue','decline','endorse','emergency','profile','assign','list','history','submit','approve','return','withdraw','cancel')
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
            officer:=viewer.role='admin' AND viewer.security_reviewer;
            IF step IN ('queue','decline','endorse') AND NOT officer THEN RETURN NULL; END IF;
            IF step IN ('list','history','profile','queue') THEN
                PERFORM FROM public.organisations WHERE id=org FOR SHARE;
            ELSE
                IF step<>'workflow' AND step NOT IN ('endorse','decline') AND (NOT manager OR series IS NULL OR (asset IS NULL AND step<>'assign') OR revision IS NULL) THEN RETURN NULL; END IF;
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            IF (SELECT policies FROM public.file_rules WHERE organisation_id=org
                    ORDER BY version DESC LIMIT 1) IS NOT TRUE THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            today:=(stamp AT TIME ZONE 'UTC')::date;
            SELECT * INTO flow FROM public.policy_workflows WHERE organisation_id=org
                ORDER BY version DESC LIMIT 1;
            IF step='workflow' THEN
                -- A pending review cannot be downgraded by changing the company route.
                IF viewer.role<>'root_owner' OR revision IS DISTINCT FROM coalesce(flow.version,0)
                    OR (filters->>'route') IS NULL OR filters->>'route' NOT IN ('owner','security','urgent')
                    OR EXISTS(SELECT FROM public.policy_versions WHERE organisation_id=org AND status='pending')
                    THEN RETURN NULL; END IF;
                INSERT INTO public.policy_workflows(organisation_id,version,route,actor)
                    VALUES(org,revision+1,filters->>'route',viewer.user_id) RETURNING * INTO flow;
            ELSIF step IN ('profile','assign') THEN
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
                INSERT INTO public.policy_versions(organisation_id,policy_id,version,file_id,sealed,author,status,starts_on,expires_on,restored_from,audience,review_route)
                    VALUES(org,series,revision,asset,payload,viewer.user_id,'pending',begins,ends,source_rev,filters,coalesce(flow.route,'owner'));
            ELSIF step='decline' THEN
                UPDATE public.policy_versions SET status='returned',reviewer=viewer.user_id,decided_at=stamp
                WHERE organisation_id=org AND policy_id=series AND version=revision AND file_id=asset
                    AND status='pending' AND review_route<>'owner' AND author<>viewer.user_id
                    AND endorsed_by IS NULL;
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF step='endorse' THEN
                UPDATE public.policy_versions SET endorsed_by=viewer.user_id, endorsed_at=stamp,
                    endorsed_epoch=viewer.site_epoch
                WHERE organisation_id=org AND policy_id=series AND version=revision AND file_id=asset
                    AND status='pending' AND review_route<>'owner' AND author<>viewer.user_id
                    AND endorsed_by IS NULL;
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF step IN ('approve','emergency','return','withdraw','cancel') THEN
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
                    IF step IN ('approve','emergency') THEN
                        IF step='emergency' THEN
                            IF target.review_route<>'urgent' OR target.endorsed_by IS NOT NULL
                                OR target.version<>1 OR target.starts_on>today OR target.expires_on IS NULL
                                OR target.expires_on>today+7 OR (filters->>'reason') IS NULL
                                OR filters->>'reason' NOT IN ('safety','outage','legal')
                                OR (filters->>'incident') IS NULL OR filters->>'incident' !~ '^[A-Z0-9][A-Z0-9_-]{2,31}$'
                                THEN RETURN NULL; END IF;
                        ELSIF target.review_route<>'owner' THEN
                            -- Recheck the independent signer's live authority at publication.
                            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                                WHERE m.organisation_id=org AND m.user_id=target.endorsed_by
                                AND m.user_id<>viewer.user_id AND m.user_id<>target.author
                                AND m.site_epoch=target.endorsed_epoch AND m.role='admin' AND m.security_reviewer
                                AND NOT m.suspended AND m.terminated_at IS NULL
                                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
                            IF NOT FOUND THEN RETURN NULL; END IF;
                        END IF;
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
                    UPDATE public.policy_versions SET status=CASE WHEN step IN ('approve','emergency') THEN 'approved' ELSE 'returned' END,
                        emergency_reason=CASE WHEN step='emergency' THEN filters->>'reason' END,
                        incident=CASE WHEN step='emergency' THEN filters->>'incident' END,
                        reviewer=viewer.user_id,decided_at=stamp WHERE file_id=asset;
                END IF;
            ELSIF step='history' AND (NOT manager OR series IS NULL) THEN RETURN NULL;
            END IF;
            SELECT jsonb_agg((CASE WHEN manager OR step IN ('queue','decline','endorse') THEN
                jsonb_build_object('review_route',p.review_route,'endorsed_at',p.endorsed_at,
                    'emergency_reason',p.emergency_reason,'incident',p.incident,
                    'emergency_available',p.review_route='urgent' AND p.version=1 AND p.status='pending'
                        AND p.endorsed_by IS NULL AND coalesce(p.starts_on,today)=today
                        AND p.expires_on BETWEEN today+1 AND today+7)
                ELSE '{}'::jsonb END) || jsonb_build_object('policy_id',p.policy_id,'version',p.version,
                'file_id',p.file_id,'status',public.policy_state(p,stamp),
                'starts_on',p.starts_on,'expires_on',p.expires_on,'restored_from',p.restored_from,
                'audience',p.audience,'conflict',CASE WHEN p.status='pending' THEN public.policy_conflict(p,stamp) ELSE false END,
                'replaced_at',p.replaced_at,'sealed',encode(p.sealed,'base64'),
                'submitted_at',p.submitted_at,'decided_at',p.decided_at,'withdrawn_at',p.withdrawn_at)
                ORDER BY p.submitted_at DESC,p.version DESC) INTO rows_json
            FROM public.policy_versions p WHERE p.organisation_id=org AND
                CASE WHEN step='queue' THEN p.status='pending' AND p.author<>viewer.user_id
                        AND p.review_route<>'owner' AND p.endorsed_by IS NULL
                     WHEN step IN ('endorse','decline') THEN p.file_id=asset
                     WHEN step NOT IN ('list','workflow') THEN p.policy_id=series
                     WHEN manager THEN p.version=(SELECT max(v.version) FROM public.policy_versions v
                        WHERE v.organisation_id=org AND v.policy_id=p.policy_id)
                     ELSE public.policy_state(p,stamp)='approved' AND public.file_access(sid,org,'read',NULL,NULL,NULL,
                        NULL,NULL,NULL,'policy',p.file_id,NULL) IS NOT NULL END;
            RETURN jsonb_build_object('items',coalesce(rows_json,'[]'::jsonb),
                'can_review',officer AND coalesce(flow.route,'owner')<>'owner',
                'workflow',CASE WHEN manager THEN jsonb_build_object('route',coalesce(flow.route,'owner'),
                    'version',coalesce(flow.version,0)) END);
        END $$
    """)
    fn = "public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea,date,date,integer,jsonb,uuid)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve policy versions and review history.")
