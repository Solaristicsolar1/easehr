"""Queue verification requests and lease them to the dedicated mail worker."""

from alembic import op

revision = "0006_verification_outbox"
down_revision = "0005_mailer_grant"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.verification_outbox (
            user_id uuid CONSTRAINT pk_verification_outbox PRIMARY KEY
                CONSTRAINT fk_verification_outbox_user_id_users
                REFERENCES public.users(id) ON DELETE CASCADE,
            state varchar(12) NOT NULL,
            attempts integer NOT NULL,
            due_at timestamptz,
            claim_id uuid,
            CONSTRAINT ck_verification_outbox_attempts CHECK (attempts BETWEEN 0 AND 5),
            CONSTRAINT ck_verification_outbox_state CHECK (
                state IN ('queued','sending','sent','dead')
                AND (state = 'sending') = (claim_id IS NOT NULL)
                AND (state IN ('sending','queued')) = (due_at IS NOT NULL)
            )
        )
    """)
    op.execute("""
        CREATE INDEX ix_verification_outbox_due_at ON public.verification_outbox(due_at)
        WHERE due_at IS NOT NULL
    """)
    op.execute("""
        REVOKE ALL ON public.verification_outbox FROM PUBLIC, easehr_runtime, easehr_mailer
    """)
    op.execute("ALTER TABLE public.verification_outbox ENABLE ROW LEVEL SECURITY")
    op.execute("""
        CREATE FUNCTION public.cancel_verification_job() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            DELETE FROM public.verification_outbox WHERE user_id = OLD.id;
            RETURN NEW;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.cancel_verification_job() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER cancel_verification_job AFTER UPDATE ON public.users
        FOR EACH ROW WHEN (OLD.email IS DISTINCT FROM NEW.email
            OR OLD.disabled_at IS DISTINCT FROM NEW.disabled_at
            OR OLD.email_verified_at IS DISTINCT FROM NEW.email_verified_at)
        EXECUTE FUNCTION public.cancel_verification_job()
    """)
    op.execute("""
        CREATE FUNCTION public.enqueue_verification(uid uuid) RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            PERFORM 1 FROM public.users WHERE id = uid AND disabled_at IS NULL
                AND email_verified_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN RETURN; END IF;
            IF EXISTS (SELECT FROM public.email_verifications WHERE user_id = uid
                AND issued_at > clock_timestamp() - interval '60 seconds')
            THEN RETURN; END IF;
            INSERT INTO public.verification_outbox AS job (user_id,state,attempts,due_at)
            VALUES (uid,'queued',0,clock_timestamp())
            ON CONFLICT (user_id) DO UPDATE
            SET state='queued', attempts=0, due_at=excluded.due_at
            WHERE job.state IN ('sent','dead');
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.enqueue_verification(uuid) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.enqueue_verification(uuid) TO easehr_runtime"
    )
    op.execute("""
        CREATE FUNCTION public.claim_verification(digest bytea)
        RETURNS TABLE (uid uuid, lease uuid, recipient text)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            tries integer;
        BEGIN
            SELECT j.user_id, j.attempts INTO uid, tries
            FROM public.verification_outbox j
            JOIN public.users u ON u.id = j.user_id
            WHERE j.due_at <= statement_timestamp()
                AND u.disabled_at IS NULL AND u.email_verified_at IS NULL
            ORDER BY j.due_at, j.user_id
            LIMIT 1 FOR UPDATE OF u, j SKIP LOCKED;
            IF NOT FOUND THEN RETURN; END IF;

            IF tries >= 5 THEN
                UPDATE public.verification_outbox
                SET state='dead', claim_id=NULL, due_at=NULL WHERE user_id=uid;
                RETURN NEXT;
                RETURN;
            END IF;

            recipient := public.issue_email_verification(uid, digest);
            IF recipient IS NULL THEN
                -- Another issuance path may have started the resend cooldown.
                UPDATE public.verification_outbox
                SET state='queued', claim_id=NULL, due_at=clock_timestamp()+interval '60 seconds'
                WHERE user_id=uid;
                RETURN;
            END IF;
            lease := gen_random_uuid();
            UPDATE public.verification_outbox
            SET state='sending', attempts=tries+1, claim_id=lease,
                due_at=clock_timestamp()+interval '2 minutes'
            WHERE user_id=uid;
            RETURN NEXT;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.claim_verification(bytea) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.claim_verification(bytea) TO easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.finish_verification(uid uuid, lease uuid, outcome text)
        RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            UPDATE public.verification_outbox
            SET claim_id=NULL,
                state=CASE WHEN outcome='sent' THEN 'sent'
                           WHEN outcome='retry' AND attempts<5 THEN 'queued'
                           ELSE 'dead' END,
                due_at=CASE WHEN outcome='retry' AND attempts<5
                    THEN clock_timestamp()+interval '60 seconds' * (1 << (attempts-1))
                    ELSE NULL END
            WHERE user_id=uid AND claim_id=lease AND state='sending'
                AND due_at > clock_timestamp() AND outcome IN ('sent','retry','dead')
            RETURNING state
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.finish_verification(uuid,uuid,text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.finish_verification(uuid,uuid,text) TO easehr_mailer"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER cancel_verification_job ON public.users")
    op.execute("DROP FUNCTION public.cancel_verification_job()")
    op.execute("DROP FUNCTION public.finish_verification(uuid,uuid,text)")
    op.execute("DROP FUNCTION public.claim_verification(bytea)")
    op.execute("DROP FUNCTION public.enqueue_verification(uuid)")
    op.execute("DROP TABLE public.verification_outbox")
