"""Append-only snapshots of a worker's agreement within one company."""

from alembic import op

revision = "0022_worker_agreements"
down_revision = "0021_locations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.worker_agreements(
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, version integer NOT NULL,
            actor uuid NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            relationship text NOT NULL CHECK(relationship IN ('employee','contractor','agency')),
            term text NOT NULL CHECK(term IN ('open','fixed','project')),
            starts_on date NOT NULL, ends_on date,
            CHECK(ends_on IS NULL OR ends_on >= starts_on),
            CHECK((term <> 'open' OR ends_on IS NULL) AND (term <> 'fixed' OR ends_on IS NOT NULL)),
            PRIMARY KEY(organisation_id,member_id,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.worker_agreements ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.worker_agreements FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.worker_agreement(sid uuid, org uuid, target uuid, action text,
            expected integer, kind text, duration text, starts date, ends date, before_version integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            person uuid; profile jsonb; latest public.worker_agreements%ROWTYPE;
            can_write boolean; entries jsonb;
        BEGIN
            IF action IS NULL OR action NOT IN ('history','record') THEN RETURN NULL; END IF;
            IF action='record' THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            SELECT user_id INTO person FROM public.login_sessions WHERE id=sid AND bound_pair FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            -- Reuse workforce's live tenant, role, active owner and session freshness checks.
            profile:=public.workforce(sid,org,'profile',target,NULL,NULL,NULL,NULL);
            IF profile IS NULL OR NOT (profile ? 'history') THEN RETURN NULL; END IF;
            can_write:=coalesce((profile->>'edit')::boolean,false);
            SELECT * INTO latest FROM public.worker_agreements WHERE organisation_id=org
                AND member_id=target ORDER BY version DESC LIMIT 1;
            IF action='record' THEN
                IF NOT can_write OR expected IS DISTINCT FROM coalesce(latest.version,0)
                    OR kind IS NULL OR kind NOT IN ('employee','contractor','agency')
                    OR duration IS NULL OR duration NOT IN ('open','fixed','project')
                    OR starts IS NULL OR starts < latest.starts_on OR ends < starts
                    OR (duration='fixed' AND ends IS NULL) OR (duration='open' AND ends IS NOT NULL)
                    THEN RETURN NULL; END IF;
                INSERT INTO public.worker_agreements(organisation_id,member_id,version,actor,
                    relationship,term,starts_on,ends_on)
                VALUES(org,target,expected+1,person,kind,duration,starts,ends);
                RETURN jsonb_build_object('version',expected+1);
            END IF;
            SELECT coalesce(jsonb_agg(to_jsonb(r) ORDER BY r.version DESC),'[]'::jsonb)
                INTO entries FROM (SELECT version,relationship,term,starts_on,ends_on FROM
                public.worker_agreements WHERE organisation_id=org AND member_id=target
                AND (before_version IS NULL OR version<before_version)
                ORDER BY version DESC LIMIT 25) r;
            RETURN jsonb_build_object('manage',can_write,'version',coalesce(latest.version,0),'entries',entries);
        END $$
    """)
    signature = "public.worker_agreement(uuid,uuid,uuid,text,integer,text,text,date,date,integer)"
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve agreement history with a reviewed forward migration.")
