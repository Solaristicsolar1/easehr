"""Company-wide policy versions and independent decisions."""

from alembic import op

revision = "0041_policy_versions"
down_revision = "0040_file_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.policy_versions(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            policy_id uuid NOT NULL, version integer NOT NULL CHECK(version BETWEEN 1 AND 50),
            file_id uuid NOT NULL CONSTRAINT uq_policy_versions_file_id UNIQUE, sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 29 AND 30000),
            author uuid NOT NULL, submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            status varchar(12) NOT NULL CHECK(status IN ('pending','approved','returned','superseded','withdrawn')),
            reviewer uuid, decided_at timestamptz, withdrawn_by uuid, withdrawn_at timestamptz,
            PRIMARY KEY(organisation_id,policy_id,version),
            CHECK(author<>reviewer),
            CHECK((status='pending' AND reviewer IS NULL AND decided_at IS NULL)
                OR (status<>'pending' AND reviewer IS NOT NULL AND decided_at IS NOT NULL)))
    """)
    for state in ("pending", "approved"):
        op.execute(
            f"CREATE UNIQUE INDEX policy_one_{state} ON public.policy_versions(organisation_id,policy_id) WHERE status='{state}'"
        )
    op.execute("ALTER TABLE public.policy_versions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.policy_versions FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.company_policies(sid uuid, org uuid, step text, series uuid,
            revision integer, asset uuid, payload bytea) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; target public.policy_versions%ROWTYPE;
            manager boolean; stamp timestamptz; rows_json jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','history','submit','approve','return','withdraw')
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
            IF step='submit' THEN
                IF viewer.role<>'hr' OR payload IS NULL OR revision NOT BETWEEN 1 AND 50
                    OR revision<>(SELECT coalesce(max(version),0)+1 FROM public.policy_versions
                        WHERE organisation_id=org AND policy_id=series)
                    OR EXISTS(SELECT FROM public.policy_versions WHERE organisation_id=org
                        AND policy_id=series AND status='pending')
                    OR (revision=1 AND (SELECT count(*) FROM public.policy_versions
                        WHERE organisation_id=org AND version=1)>=30)
                    THEN RETURN NULL; END IF;
                INSERT INTO public.policy_versions(organisation_id,policy_id,version,file_id,sealed,author,status)
                    VALUES(org,series,revision,asset,payload,viewer.user_id,'pending');
            ELSIF step IN ('approve','return','withdraw') THEN
                SELECT * INTO target FROM public.policy_versions WHERE organisation_id=org
                    AND policy_id=series AND version=revision AND file_id=asset FOR UPDATE;
                IF NOT FOUND OR viewer.role<>'root_owner' THEN RETURN NULL; END IF;
                IF step='withdraw' THEN
                    IF target.status<>'approved' THEN RETURN NULL; END IF;
                    UPDATE public.file_scopes SET revoked_at=stamp WHERE organisation_id=org AND file_id=asset;
                    UPDATE public.policy_versions SET status='withdrawn',withdrawn_by=viewer.user_id,
                        withdrawn_at=stamp WHERE file_id=asset;
                ELSE
                    IF target.status<>'pending' OR target.author=viewer.user_id THEN RETURN NULL; END IF;
                    IF step='approve' THEN
                        UPDATE public.file_scopes f SET revoked_at=stamp FROM public.policy_versions p
                            WHERE p.organisation_id=org AND p.policy_id=series AND p.status='approved'
                            AND f.organisation_id=org AND f.file_id=p.file_id;
                        UPDATE public.policy_versions SET status='superseded'
                            WHERE organisation_id=org AND policy_id=series AND status='approved';
                        INSERT INTO public.file_scopes(organisation_id,file_id,kind,audience,approved_at,expires_at)
                            VALUES(org,asset,'policy','company',stamp,'infinity');
                    END IF;
                    UPDATE public.policy_versions SET status=CASE WHEN step='approve' THEN 'approved' ELSE 'returned' END,
                        reviewer=viewer.user_id,decided_at=stamp WHERE file_id=asset;
                END IF;
            ELSIF step='history' AND (NOT manager OR series IS NULL) THEN RETURN NULL;
            END IF;
            SELECT jsonb_agg(jsonb_build_object('policy_id',p.policy_id,'version',p.version,
                'file_id',p.file_id,'status',p.status,'sealed',encode(p.sealed,'base64'),
                'submitted_at',p.submitted_at,'decided_at',p.decided_at,'withdrawn_at',p.withdrawn_at)
                ORDER BY p.submitted_at DESC,p.version DESC) INTO rows_json
            FROM public.policy_versions p WHERE p.organisation_id=org AND
                CASE WHEN step<>'list' THEN p.policy_id=series
                     WHEN manager THEN p.version=(SELECT max(v.version) FROM public.policy_versions v
                        WHERE v.organisation_id=org AND v.policy_id=p.policy_id)
                     ELSE p.status='approved' AND public.file_access(sid,org,'read',NULL,NULL,NULL,
                        NULL,NULL,NULL,'policy',p.file_id,NULL) IS NOT NULL END;
            RETURN jsonb_build_object('items',coalesce(rows_json,'[]'::jsonb));
        END $$
    """)
    fn = "public.company_policies(uuid,uuid,text,uuid,integer,uuid,bytea)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve policy versions and review history.")
