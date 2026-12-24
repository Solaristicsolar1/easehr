"""Time-bounded policy access and reviewed restoration."""

from alembic import op

revision = "0042_policy_lifecycle"
down_revision = "0041_policy_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.policy_versions
            ADD COLUMN starts_on date,
            ADD COLUMN expires_on date,
            ADD COLUMN restored_from integer,
            ADD COLUMN replaced_at timestamptz,
            ADD CHECK(expires_on>starts_on),
            ADD CHECK(restored_from BETWEEN 1 AND version-1)
    """)
    # Multiple decisions can be approved. Only one can be in force at a time.
    op.execute("DROP INDEX public.policy_one_approved")
    op.execute(
        "DROP FUNCTION public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea)"
    )
    op.execute("""
        CREATE FUNCTION public.policy_state(p public.policy_versions, stamp timestamptz)
        RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT CASE
                WHEN p.status='withdrawn' AND p.withdrawn_at<(p.starts_on::timestamp AT TIME ZONE 'UTC') THEN 'cancelled'
                WHEN p.status<>'approved' THEN p.status
                WHEN p.replaced_at<=stamp THEN 'superseded'
                WHEN p.expires_on::timestamp AT TIME ZONE 'UTC'<=stamp THEN 'expired'
                WHEN p.starts_on::timestamp AT TIME ZONE 'UTC'>stamp THEN 'scheduled'
                ELSE 'approved' END
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.policy_state(public.policy_versions,timestamptz) FROM PUBLIC"
    )
    op.execute("""
        CREATE FUNCTION public.company_policies(sid uuid, org uuid, step text, series uuid,
            revision integer, asset uuid, payload bytea, begins date, ends date, source_rev integer) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; target public.policy_versions%ROWTYPE;
            activation timestamptz; today date; manager boolean; stamp timestamptz; rows_json jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','history','submit','approve','return','withdraw','cancel')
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
            IF step IN ('list','history') THEN
                PERFORM FROM public.organisations WHERE id=org FOR SHARE;
            ELSE
                IF NOT manager OR series IS NULL OR asset IS NULL OR revision IS NULL THEN RETURN NULL; END IF;
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            IF (SELECT policies FROM public.file_rules WHERE organisation_id=org
                    ORDER BY version DESC LIMIT 1) IS NOT TRUE THEN RETURN NULL; END IF;
            stamp:=clock_timestamp();
            today:=(stamp AT TIME ZONE 'UTC')::date;
            IF step='submit' THEN
                IF begins<today OR ends<=coalesce(begins,today)
                    OR (source_rev IS NOT NULL AND NOT EXISTS(
                        SELECT FROM public.policy_versions p WHERE p.organisation_id=org
                        AND p.policy_id=series AND p.version=source_rev AND source_rev<revision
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
                INSERT INTO public.policy_versions(organisation_id,policy_id,version,file_id,sealed,author,status,starts_on,expires_on,restored_from)
                    VALUES(org,series,revision,asset,payload,viewer.user_id,'pending',begins,ends,source_rev);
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
                        IF target.starts_on<today OR target.expires_on<=today THEN RETURN NULL; END IF;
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
    fn = "public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea,date,date,integer)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve policy versions and review history.")
