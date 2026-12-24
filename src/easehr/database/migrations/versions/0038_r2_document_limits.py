"""Reserve a company upload attempt before sending bytes to R2."""

from alembic import op

revision = "0038_r2_document_limits"
down_revision = "0037_vacancy_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.reserve_document_put(sid uuid, org uuid, member uuid,
            doc uuid, kind text, expiry date) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF public.documents(sid,org,member,'prepare',doc,kind,expiry,NULL) IS NULL
                THEN RETURN false; END IF;
            RETURN public.take_verification_slot(
                sha256('r2-document:'::bytea || uuid_send(org)),50,interval '1 day');
        END $$
    """)
    signature = "public.reserve_document_put(uuid,uuid,uuid,uuid,text,date)"
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION public.reserve_document_put(uuid,uuid,uuid,uuid,text,date)"
    )
