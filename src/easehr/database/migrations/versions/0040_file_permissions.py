"""Separate policy, CV and photo permissions. Only trusted ingestion can add metadata."""

from alembic import op

revision = "0040_file_permissions"
down_revision = "0039_document_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.file_rules(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            version integer NOT NULL CHECK(version>0), actor uuid NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            policies boolean NOT NULL, policy_search boolean NOT NULL,
            cvs boolean NOT NULL, photos boolean NOT NULL, directory_photos boolean NOT NULL,
            PRIMARY KEY(organisation_id,version),
            CHECK(NOT policy_search OR policies), CHECK(NOT directory_photos OR photos))
    """)
    op.execute("""
        CREATE TABLE public.file_scopes(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            file_id uuid NOT NULL, kind varchar(12) NOT NULL, audience varchar(12) NOT NULL,
            member_id uuid, member_epoch uuid, application_id uuid,
            approved_at timestamptz, expires_at timestamptz NOT NULL, revoked_at timestamptz,
            PRIMARY KEY(organisation_id,file_id),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            CHECK(
                (kind='policy' AND audience IN ('company','hr') AND member_id IS NULL
                  AND member_epoch IS NULL AND application_id IS NULL)
                OR (kind='cv' AND audience='reviewer' AND application_id IS NOT NULL
                  AND member_id IS NOT NULL AND member_epoch IS NOT NULL)
                OR (kind='photo' AND audience IN ('private','directory') AND application_id IS NULL
                  AND member_id IS NOT NULL AND member_epoch IS NOT NULL)))
    """)
    for table in ("file_rules", "file_scopes"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON public.{table} FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
        )
    op.execute("""
        CREATE FUNCTION public.file_access(sid uuid, org uuid, operation text, rev integer,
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
                (item.audience='company' OR viewer.role='hr') THEN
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
    fn = "public.file_access(uuid,uuid,text,integer,boolean,boolean,boolean,boolean,boolean,text,uuid,uuid)"
    op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC,easehr_runtime,easehr_mailer")
    op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve company approval history with a forward migration.")
