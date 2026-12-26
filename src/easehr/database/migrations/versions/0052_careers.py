"""Publish an approved vacancy to a separate, read-only careers surface."""

from alembic import op

revision = "0052_careers"
down_revision = "0051_vacancy_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.organisations ADD COLUMN careers_id uuid NOT NULL DEFAULT gen_random_uuid()
            CONSTRAINT uq_organisations_careers_id UNIQUE
    """)
    op.execute("""
        CREATE TABLE public.careers_listings(
            receipt uuid PRIMARY KEY REFERENCES public.vacancy_versions(receipt) ON DELETE CASCADE,
            listing_id uuid NOT NULL DEFAULT gen_random_uuid() CONSTRAINT uq_careers_listings_listing_id UNIQUE,
            published_by uuid NOT NULL, published_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            country text NOT NULL CHECK(country ~ '^[A-Z]{2}$'),
            closes_on date NOT NULL, posting jsonb NOT NULL CHECK(jsonb_typeof(posting)='object'))
    """)
    op.execute("ALTER TABLE public.careers_listings ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.careers_listings FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.publish_vacancy(sid uuid,org uuid,job uuid,rev integer,
            token uuid,closing date,region text,content jsonb)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE actor uuid;
        BEGIN
            SELECT m.user_id INTO actor FROM public.login_sessions s
                JOIN public.users u ON u.id=s.user_id
                JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
                WHERE s.id=sid AND s.method='passkey' AND s.bound_pair
                    AND s.created_at>clock_timestamp()-interval '5 minutes'
                    AND s.last_seen>clock_timestamp()-interval '15 minutes'
                    AND m.role='root_owner' AND m.terminated_at IS NULL AND NOT m.suspended
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m,u;
            IF NOT FOUND THEN RETURN false; END IF;
            PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            INSERT INTO public.careers_listings(receipt,published_by,country,closes_on,posting)
                SELECT v.receipt,actor,region,v.closes_on,content FROM public.vacancy_versions v
                WHERE v.organisation_id=org AND v.vacancy_id=job AND v.version=rev
                    AND v.receipt=token AND v.status='approved' AND v.author<>actor
                    AND v.closes_on=closing AND closing>=(clock_timestamp() AT TIME ZONE 'UTC')::date
                    AND NOT EXISTS(SELECT FROM public.vacancy_versions newer
                        WHERE newer.organisation_id=org AND newer.vacancy_id=job AND newer.version>rev)
                ON CONFLICT(receipt) DO NOTHING;
            RETURN FOUND;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.careers_links(sid uuid,org uuid,tokens uuid[])
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF (public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope'
                IN ('root_owner','hr')) IS NOT TRUE THEN RETURN NULL; END IF;
            RETURN (SELECT coalesce(jsonb_object_agg(l.receipt,jsonb_build_object(
                    'company',o.careers_id,'listing',l.listing_id,'country',l.country,
                    'published_at',l.published_at)),'{}'::jsonb)
                FROM public.careers_listings l JOIN public.vacancy_versions v ON v.receipt=l.receipt
                JOIN public.organisations o ON o.id=v.organisation_id
                WHERE v.organisation_id=org AND v.receipt=ANY(tokens));
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.careers_page(company uuid,listing uuid,cursor_id uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT CASE WHEN count(*)>0 THEN jsonb_build_object('company',min(name),
                'items',jsonb_agg(jsonb_build_object('id',listing_id,'posted',published_at,
                    'closes',closes_on,'country',country,'content',posting) ORDER BY listing_id)) END
            FROM (
                SELECT o.name,l.listing_id,l.published_at,l.closes_on,l.country,l.posting
                FROM public.organisations o JOIN public.vacancy_versions v ON v.organisation_id=o.id
                JOIN public.careers_listings l ON l.receipt=v.receipt
                WHERE o.careers_id=company AND v.status='approved' AND l.closes_on=v.closes_on
                    AND v.closes_on>=(statement_timestamp() AT TIME ZONE 'UTC')::date
                    AND (listing IS NULL OR l.listing_id=listing)
                    AND (cursor_id IS NULL OR l.listing_id>cursor_id)
                    AND NOT EXISTS(SELECT FROM public.vacancy_versions newer
                        WHERE newer.organisation_id=o.id AND newer.vacancy_id=v.vacancy_id
                        AND newer.version>v.version)
                ORDER BY l.listing_id LIMIT 21
            ) jobs
        $$
    """)
    for name, role in (
        ("publish_vacancy(uuid,uuid,uuid,integer,uuid,date,text,jsonb)", "easehr_mfa"),
        ("careers_links(uuid,uuid,uuid[])", "easehr_mfa"),
        ("careers_page(uuid,uuid,uuid)", "easehr_runtime"),
    ):
        op.execute(
            f"REVOKE ALL ON FUNCTION public.{name} FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
        )
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{name} TO {role}")


def downgrade() -> None:
    raise RuntimeError("Preserve publication receipts and public links.")
