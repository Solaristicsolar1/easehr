"""Company onboarding agent controls and invitation-specific capability check."""

from alembic import op

revision = "0071_onboarding_agent"
down_revision = "0070_scoped_tasks"
branch_labels = None
depends_on = None

SIGNATURE = "public.onboarding_control(uuid,uuid,text,uuid,integer)"


def upgrade():
    op.execute("""ALTER TABLE public.organisations
      ADD COLUMN onboarding_mode text NOT NULL DEFAULT 'disabled'
        CHECK(onboarding_mode IN ('disabled','observe','suggest','approval','autonomous')),
      ADD COLUMN onboarding_revision integer NOT NULL DEFAULT 1""")
    op.execute("""CREATE FUNCTION public.onboarding_control(sid uuid, org uuid, choice text, item uuid, expected integer)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    DECLARE actor_id uuid; current_mode text; revision integer; pending integer;
    BEGIN
      SELECT s.user_id INTO actor_id FROM public.login_sessions s JOIN public.users u ON u.id=s.user_id
        JOIN public.memberships m ON m.user_id=u.id AND m.organisation_id=org
        WHERE s.id=sid AND s.method='totp' AND s.created_at>clock_timestamp()-interval '5 minutes'
          AND s.last_seen>clock_timestamp()-interval '15 minutes' AND u.disabled_at IS NULL
          AND u.email_verified_at IS NOT NULL AND NOT m.suspended AND m.terminated_at IS NULL
          AND m.role='root_owner' FOR UPDATE OF u FOR SHARE OF s,m;
      IF NOT FOUND THEN RETURN NULL; END IF;
      IF choice IS NOT NULL THEN
        UPDATE public.organisations SET onboarding_mode=choice,onboarding_revision=onboarding_revision+1
          WHERE id=org AND onboarding_revision=expected AND item IS NULL;
        IF NOT FOUND THEN RETURN NULL; END IF;
        INSERT INTO public.permission_log(organisation_id,actor,operation,scope)
          VALUES(org,actor_id,'onboarding_mode',jsonb_build_object('mode',choice,'revision',expected+1));
      END IF;
      SELECT onboarding_mode,onboarding_revision INTO current_mode,revision FROM public.organisations WHERE id=org FOR SHARE;
      IF choice IS NULL AND expected IS NOT NULL AND expected<>revision THEN RETURN NULL; END IF;
      IF item IS NOT NULL AND (current_mode='disabled' OR NOT EXISTS(
        SELECT FROM public.invitations i JOIN public.positions p ON p.id=i.position_id AND p.organisation_id=org
        WHERE i.id=item AND i.organisation_id=org AND i.role='employee' AND i.state='requested'
          AND i.expires_at>clock_timestamp() AND p.active)) THEN RETURN NULL; END IF;
      IF current_mode<>'disabled' THEN
        SELECT count(*) INTO pending FROM public.invitations WHERE organisation_id=org
            AND role='employee' AND state='requested' AND expires_at>clock_timestamp();
      END IF;
      RETURN jsonb_build_object('mode',current_mode,'revision',revision,'pending',pending);
    END $$""")
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO easehr_mfa")


def downgrade():
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.execute(
        "ALTER TABLE public.organisations DROP COLUMN onboarding_mode,DROP COLUMN onboarding_revision"
    )
