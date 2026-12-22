"""Durable leave deadlines with transactional processing."""

from alembic import op

revision = "0023_leave_events"
down_revision = "0022_worker_agreements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.leave_requests DROP CONSTRAINT leave_requests_state_check,
            ADD CONSTRAINT leave_requests_state_check CHECK
            (state IN ('pending','approved','rejected','withdrawn','cancelled','expired'))
    """)
    op.execute("""
        CREATE TABLE public.leave_events(
            request_id uuid PRIMARY KEY REFERENCES public.leave_requests(id) ON DELETE CASCADE,
            due_on date NOT NULL,
            outcome text CHECK (outcome IN ('expired','superseded')),
            completed_at timestamptz,
            CHECK ((completed_at IS NULL) = (outcome IS NULL)))
    """)
    op.execute("""
        CREATE INDEX leave_events_due ON public.leave_events(due_on,request_id)
        WHERE completed_at IS NULL
    """)
    op.execute("ALTER TABLE public.leave_events ENABLE ROW LEVEL SECURITY")
    op.execute("""
        REVOKE ALL ON public.leave_events FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer
    """)
    op.execute("""
        CREATE FUNCTION public.schedule_leave_expiry() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF TG_OP='UPDATE' AND OLD.state=NEW.state THEN RETURN NULL; END IF;
            IF NEW.state='pending' THEN
                INSERT INTO public.leave_events(request_id,due_on) VALUES(NEW.id,NEW.starts+1);
            ELSE
                UPDATE public.leave_events SET completed_at=clock_timestamp(),
                    outcome=CASE WHEN NEW.state='expired' THEN 'expired' ELSE 'superseded' END
                    WHERE request_id=NEW.id AND completed_at IS NULL;
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.schedule_leave_expiry() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER track_leave_deadline AFTER INSERT OR UPDATE OF state
        ON public.leave_requests FOR EACH ROW EXECUTE FUNCTION public.schedule_leave_expiry()
    """)
    op.execute("""
        INSERT INTO public.leave_events(request_id,due_on)
        SELECT id,starts+1 FROM public.leave_requests WHERE state='pending'
    """)
    # Lock requests first, matching the order taken by human decisions and the trigger.
    op.execute("""
        CREATE FUNCTION public.process_leave_deadline() RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            today date := (clock_timestamp() AT TIME ZONE 'UTC')::date;
            ticket uuid;
        BEGIN
            SELECT r.id INTO ticket FROM public.leave_events e
            JOIN public.leave_requests r ON r.id=e.request_id
            WHERE e.completed_at IS NULL AND e.due_on<=today
                AND r.state='pending' AND r.starts<today
            ORDER BY e.due_on,e.request_id LIMIT 1 FOR UPDATE OF r SKIP LOCKED;
            IF NOT FOUND THEN RETURN false; END IF;
            UPDATE public.leave_requests SET state='expired',closed_at=clock_timestamp()
                WHERE id=ticket AND state='pending' AND starts<today;
            RETURN FOUND;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.process_leave_deadline() FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.process_leave_deadline() TO easehr_runtime"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Preserve completed deadlines with a reviewed forward migration."
    )
