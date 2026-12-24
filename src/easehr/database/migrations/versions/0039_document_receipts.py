"""Track attempted R2 uploads and fence cleanup against late registration."""

from alembic import op

revision = "0039_document_receipts"
down_revision = "0038_r2_document_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.document_receipts(
            document_id uuid PRIMARY KEY, organisation_id uuid NOT NULL,
            storage_id bytea NOT NULL CHECK(octet_length(storage_id)=32),
            digest bytea NOT NULL CHECK(octet_length(digest)=32),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            state varchar(12) NOT NULL DEFAULT 'pending'
                CHECK(state IN ('pending','linked','cleaning','removed','missing')),
            checked_at timestamptz)
    """)
    op.execute(
        "CREATE INDEX receipt_scope ON public.document_receipts(organisation_id,storage_id,state,started_at)"
    )
    op.execute("ALTER TABLE public.document_receipts ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.document_receipts FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.reserve_document_put(uuid,uuid,uuid,uuid,text,date) FROM easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.track_document_put(sid uuid, org uuid, member uuid,
            doc uuid, kind text, expiry date, receipt bytea) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF receipt IS NULL OR octet_length(receipt)<>64 OR doc IS NULL OR
                EXISTS(SELECT FROM public.employee_documents WHERE id=doc)
                THEN RETURN false; END IF;
            IF NOT public.reserve_document_put(sid,org,member,doc,kind,expiry)
                THEN RETURN false; END IF;
            INSERT INTO public.document_receipts(document_id,organisation_id,storage_id,digest)
                VALUES(doc,org,substr(receipt,1,32),substr(receipt,33,32))
                ON CONFLICT DO NOTHING;
            RETURN FOUND;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.link_document_put() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF octet_length(NEW.sealed)=36 AND substr(NEW.sealed,1,4)='R2v1'::bytea THEN
                UPDATE public.document_receipts SET state='linked'
                    WHERE document_id=NEW.id AND organisation_id=NEW.organisation_id
                    AND digest=substr(NEW.sealed,5,32) AND state='pending';
                IF NOT FOUND THEN RAISE EXCEPTION 'Missing live upload receipt'; END IF;
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.link_document_put() FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE TRIGGER link_document_put BEFORE INSERT ON public.employee_documents
        FOR EACH ROW EXECUTE FUNCTION public.link_document_put()
    """)
    op.execute("""
        CREATE FUNCTION public.document_cleanup_candidates(org uuid, storage bytea, days integer)
        RETURNS TABLE(doc uuid, fingerprint bytea, started timestamptz)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT r.document_id,r.digest,r.started_at FROM public.document_receipts r
            WHERE r.organisation_id=org AND r.storage_id=storage
                AND (r.state='pending' OR (r.state='cleaning' AND r.checked_at<clock_timestamp()-interval '5 minutes'))
                AND days BETWEEN 7 AND 3650
                AND r.started_at<=clock_timestamp()-make_interval(days=>days)
                AND NOT EXISTS(SELECT FROM public.employee_documents d WHERE d.id=r.document_id)
            ORDER BY coalesce(r.checked_at,r.started_at),r.document_id LIMIT 100
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.document_cleanup_step(org uuid, storage bytea, days integer,
            doc_id uuid, fingerprint bytea, step text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF step IS NULL OR step NOT IN ('cleaning','removed','missing') THEN RETURN false; END IF;
            UPDATE public.document_receipts r SET state=step,checked_at=clock_timestamp()
            WHERE r.document_id=doc_id AND r.organisation_id=org AND r.storage_id=storage
              AND r.digest=fingerprint AND days BETWEEN 7 AND 3650
              AND r.started_at<=clock_timestamp()-make_interval(days=>days)
              AND NOT EXISTS(SELECT FROM public.employee_documents d WHERE d.id=r.document_id)
              AND ((step='cleaning' AND (r.state='pending' OR (r.state='cleaning'
                    AND r.checked_at<clock_timestamp()-interval '5 minutes')))
                OR (step IN ('removed','missing') AND r.state='cleaning'));
            RETURN FOUND;
        END $$
    """)
    for fn in (
        "track_document_put(uuid,uuid,uuid,uuid,text,date,bytea)",
        "document_cleanup_candidates(uuid,bytea,integer)",
        "document_cleanup_step(uuid,bytea,integer,uuid,bytea,text)",
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC,easehr_runtime,easehr_mailer"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve upload receipts with a reviewed forward migration.")
