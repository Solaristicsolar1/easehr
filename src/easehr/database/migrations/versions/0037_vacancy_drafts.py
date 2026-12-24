"""Authorize and meter private HR drafts without storing vacancy text."""

from alembic import op

revision = "0037_vacancy_drafts"
down_revision = "0036_clock_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.vacancy_draft_runs(
            id uuid PRIMARY KEY, organisation_id uuid NOT NULL, member_id uuid NOT NULL,
            epoch uuid NOT NULL, session_id uuid NOT NULL,
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(), finished_at timestamptz,
            outcome text NOT NULL CHECK(outcome IN ('started','failed','ready','withheld','limited')),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute("ALTER TABLE public.vacancy_draft_runs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.vacancy_draft_runs FROM PUBLIC,easehr_runtime,easehr_mailer,easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.vacancy_draft_gate(sid uuid,org uuid,run_id uuid,step text)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; result text;
        BEGIN
            IF step IS NULL OR step NOT IN ('start','ready','failed') OR run_id IS NULL THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.login_sessions s
                JOIN public.users u ON s.user_id=u.id JOIN public.memberships m ON m.user_id=u.id
                WHERE s.id=sid AND s.bound_pair AND s.method='passkey'
                    AND s.created_at>clock_timestamp()-interval '5 minutes'
                    AND s.last_seen>clock_timestamp()-interval '15 minutes'
                    AND m.organisation_id=org AND m.role='hr' AND NOT m.suspended AND m.terminated_at IS NULL
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                    AND EXISTS(SELECT FROM public.memberships o JOIN public.users owner ON owner.id=o.user_id
                        WHERE o.organisation_id=org AND o.role='root_owner' AND NOT o.suspended
                        AND o.terminated_at IS NULL AND owner.disabled_at IS NULL AND owner.email_verified_at IS NOT NULL)
                FOR SHARE OF m,u;
            IF step='start' THEN
                IF viewer.id IS NULL THEN RETURN NULL; END IF;
                result:='started';
                IF NOT public.take_verification_slot(sha256('draft-user'::bytea || uuid_send(viewer.id)),3,interval '1 minute')
                    OR NOT public.take_verification_slot(sha256('draft-org'::bytea || uuid_send(org)),30,interval '1 day')
                    THEN result:='limited'; END IF;
                INSERT INTO public.vacancy_draft_runs(id,organisation_id,member_id,epoch,session_id,outcome,finished_at)
                    VALUES(run_id,org,viewer.id,viewer.site_epoch,sid,result,
                        CASE WHEN result='limited' THEN clock_timestamp() END);
            ELSE
                UPDATE public.vacancy_draft_runs SET finished_at=clock_timestamp(),
                    outcome=CASE WHEN member_id=viewer.id AND epoch=viewer.site_epoch
                        AND started_at>clock_timestamp()-interval '90 seconds' THEN step ELSE 'withheld' END
                    WHERE id=run_id AND organisation_id=org AND session_id=sid AND outcome='started'
                    RETURNING outcome INTO result;
            END IF;
            RETURN result;
        END $$
    """)
    signature = "public.vacancy_draft_gate(uuid,uuid,uuid,text)"
    op.execute(
        f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO easehr_mfa")


def downgrade() -> None:
    raise RuntimeError("Preserve draft activity with a reviewed forward migration.")
