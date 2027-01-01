"""Bind personal company requests to verified mailboxes without claiming a domain."""

from alembic import op

revision = "0066_personal_companies"
down_revision = "0065_owner_registration"
branch_labels = None
depends_on = None

CORE = "onboard_core(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea)"
REVIEWER = "first_reviewer(uuid,uuid,text)"
SHARED = """('gmail.com','googlemail.com','outlook.com','hotmail.com','live.com','msn.com',
'yahoo.com','yahoo.co.uk','ymail.com','icloud.com','me.com','proton.me','protonmail.com','aol.com')"""
# Patch only the named statements. Keep all existing session, membership and approval checks.
CHANGES = [
    (
        CORE,
        "person uuid; mailbox text;",
        "personal boolean; person uuid; mailbox text;",
    ),
    (
        CORE,
        """IF mailbox='postmaster@'||host OR EXISTS(SELECT FROM public.organisations WHERE domain=host)
                  OR NOT public.take_verification_slot(sha256(convert_to('domain:'||host,'UTF8')),1,interval '1 minute')""",
        f"""personal := coalesce(requested_role='personal',false) OR host IN {SHARED};
                IF (NOT personal AND (mailbox='postmaster@'||host OR EXISTS(SELECT FROM public.organisations WHERE domain=host)))
                  OR NOT public.take_verification_slot(sha256(convert_to(CASE WHEN personal THEN 'workspace:'||person::text ELSE 'domain:'||host END,'UTF8')),1,interval '1 minute')""",
    ),
    (
        CORE,
        "INSERT INTO public.company_requests VALUES(person,host,job,label,proof,stamp+interval '30 minutes');",
        """INSERT INTO public.company_requests(applicant,domain,name,display_name,fingerprint,expires_at,owner_email)
                VALUES(person,host,job,label,proof,stamp+interval '30 minutes',CASE WHEN personal THEN mailbox END);""",
    ),
    (
        CORE,
        "'send_to','postmaster@'||host,'name',job",
        "'send_to',CASE WHEN personal THEN mailbox ELSE 'postmaster@'||host END,'personal',personal,'name',job",
    ),
    (
        CORE,
        "AND domain=split_part(mailbox,'@',2) AND expires_at>stamp",
        f"""AND domain=split_part(mailbox,'@',2) AND expires_at>stamp
                    AND (owner_email=mailbox OR (owner_email IS NULL AND domain NOT IN {SHARED}))""",
    ),
    (
        CORE,
        "INSERT INTO public.organisations(name,domain) VALUES(registration.name,registration.domain)",
        """INSERT INTO public.organisations(name,domain,personal_workspace)
                VALUES(registration.name,CASE WHEN registration.owner_email IS NULL THEN registration.domain END,
                    registration.owner_email IS NOT NULL)""",
    ),
    (
        CORE,
        "SELECT name,domain INTO company,host FROM public.organisations",
        "SELECT name,CASE WHEN personal_workspace THEN 'No verified domain' ELSE domain END INTO company,host FROM public.organisations",
    ),
    (
        REVIEWER,
        "WHERE id=org AND domain IS NOT NULL",
        "WHERE id=org AND (domain IS NOT NULL OR personal_workspace)",
    ),
]


def patch(signature, before, after):
    op.execute(f"""
        DO $migration$
        DECLARE definition text := pg_catalog.pg_get_functiondef('public.{signature}'::regprocedure);
        BEGIN
            IF cardinality(string_to_array(definition,$old${before}$old$)) <> 2 THEN
                RAISE EXCEPTION 'Unexpected onboarding function. Review before migrating.';
            END IF;
            EXECUTE replace(definition,$old${before}$old$,$new${after}$new$);
        END $migration$;
    """)


def upgrade():
    op.execute(
        "ALTER TABLE public.company_requests ADD COLUMN owner_email varchar(254)"
    )
    op.execute("""ALTER TABLE public.organisations ADD COLUMN personal_workspace boolean NOT NULL DEFAULT false,
        ADD CONSTRAINT personal_without_domain CHECK (NOT personal_workspace OR domain IS NULL)""")
    for signature, before, after in CHANGES:
        patch(signature, before, after)


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS(SELECT FROM public.organisations WHERE personal_workspace)
          OR EXISTS(SELECT FROM public.company_requests WHERE owner_email IS NOT NULL)
        THEN RAISE EXCEPTION 'Personal workspaces or requests exist. Cannot remove mailbox isolation.'; END IF;
    END $$""")
    for signature, before, after in reversed(CHANGES):
        patch(signature, after, before)
    op.execute("ALTER TABLE public.organisations DROP COLUMN personal_workspace")
    op.execute("ALTER TABLE public.company_requests DROP COLUMN owner_email")
