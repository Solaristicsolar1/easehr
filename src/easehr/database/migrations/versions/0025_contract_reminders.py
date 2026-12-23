"""One review task per latest dated agreement. No employment mutations."""

from alembic import op

revision = "0025_contract_reminders"
down_revision = "0024_confidential_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.contract_reminders(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organisation_id uuid NOT NULL, member_id uuid NOT NULL, version integer NOT NULL,
            ends_on date NOT NULL, stage text NOT NULL DEFAULT 'waiting'
                CHECK(stage IN ('waiting','upcoming','overdue')),
            CONSTRAINT uq_contract_reminders_organisation_id_member_id UNIQUE(organisation_id,member_id),
            FOREIGN KEY(organisation_id,member_id,version)
                REFERENCES public.worker_agreements(organisation_id,member_id,version) ON DELETE CASCADE)
    """)
    op.execute("CREATE INDEX contract_due ON public.contract_reminders(stage,ends_on)")
    op.execute("ALTER TABLE public.contract_reminders ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.contract_reminders FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.schedule_contract() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            DELETE FROM public.contract_reminders WHERE organisation_id=NEW.organisation_id
                AND member_id=NEW.member_id;
            IF NEW.ends_on IS NOT NULL THEN
                INSERT INTO public.contract_reminders(organisation_id,member_id,version,ends_on)
                    VALUES(NEW.organisation_id,NEW.member_id,NEW.version,NEW.ends_on);
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.schedule_contract() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER schedule_contract AFTER INSERT ON public.worker_agreements
        FOR EACH ROW EXECUTE FUNCTION public.schedule_contract()
    """)
    op.execute("""
        INSERT INTO public.contract_reminders(organisation_id,member_id,version,ends_on)
        SELECT * FROM (SELECT DISTINCT ON (organisation_id,member_id)
            organisation_id,member_id,version,ends_on FROM public.worker_agreements
            ORDER BY organisation_id,member_id,version DESC) latest WHERE ends_on IS NOT NULL
    """)
    op.execute("""
        CREATE FUNCTION public.next_contract() RETURNS TABLE(ticket uuid,days_left integer)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT r.id,r.ends_on-d.today FROM public.contract_reminders r
            CROSS JOIN (SELECT (statement_timestamp() AT TIME ZONE 'UTC')::date today) d
            WHERE (r.stage='waiting' AND r.ends_on<=d.today+30)
                OR (r.stage='upcoming' AND r.ends_on<d.today)
            ORDER BY r.ends_on,r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.route_contract(ticket uuid,destination text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE today date := (clock_timestamp() AT TIME ZONE 'UTC')::date;
        BEGIN
            UPDATE public.contract_reminders r SET stage=destination
            WHERE r.id=ticket AND r.ends_on<=today+30 AND r.stage<>destination
                AND destination=CASE WHEN r.ends_on<today THEN 'overdue' ELSE 'upcoming' END
                AND NOT EXISTS(SELECT FROM public.worker_agreements a WHERE a.organisation_id=r.organisation_id
                    AND a.member_id=r.member_id AND a.version>r.version);
            RETURN FOUND;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION public.contract_queue(sid uuid,org uuid,cursor_date date,cursor_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE access_scope text; today date := (clock_timestamp() AT TIME ZONE 'UTC')::date;
        BEGIN
            access_scope:=public.workforce(sid,org,'list',NULL,NULL,NULL,NULL,NULL)->>'scope';
            IF access_scope IS NULL OR access_scope NOT IN ('hr','root_owner')
                OR (cursor_date IS NULL)<>(cursor_id IS NULL) THEN RETURN NULL; END IF;
            RETURN jsonb_build_object('items',coalesce((SELECT jsonb_agg(to_jsonb(item) ORDER BY ends_on,member_id)
                FROM (SELECT m.display_name AS name,r.member_id,r.ends_on,r.version,
                    CASE WHEN r.ends_on<today THEN 'overdue' ELSE 'upcoming' END AS stage
                    FROM public.contract_reminders r JOIN public.memberships m
                    ON m.organisation_id=r.organisation_id AND m.id=r.member_id
                    JOIN public.users u ON u.id=m.user_id
                    WHERE r.organisation_id=org AND r.stage<>'waiting'
                    AND (access_scope='hr' OR r.stage='overdue')
                    AND m.role='employee' AND NOT m.suspended AND u.disabled_at IS NULL
                    AND u.email_verified_at IS NOT NULL
                    AND (cursor_date IS NULL OR (r.ends_on,r.member_id)>(cursor_date,cursor_id))
                    ORDER BY r.ends_on,r.member_id LIMIT 50) item),'[]'::jsonb));
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.next_contract(),public.route_contract(uuid,text),public.contract_queue(uuid,uuid,date,uuid) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.next_contract(),public.route_contract(uuid,text) TO easehr_runtime"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.contract_queue(uuid,uuid,date,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve reminder state with a reviewed forward migration.")
