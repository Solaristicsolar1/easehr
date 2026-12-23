"""Reserve fractions of an annual leave day against a versioned shift."""

from alembic import op

revision = "0033_partial_leave"
down_revision = "0032_official_duties"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.partial_leave_requests(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),organisation_id uuid NOT NULL,member_id uuid NOT NULL,
            manager_id uuid NOT NULL CHECK(manager_id<>member_id), day date NOT NULL, year integer NOT NULL,
            shift_version integer NOT NULL,policy_version integer NOT NULL,
            begins timestamptz NOT NULL,finishes timestamptz NOT NULL,minutes integer NOT NULL,
            shift_minutes integer NOT NULL, requester uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            state text NOT NULL CHECK(state IN ('pending','approved','rejected','withdrawn','cancelled')),
            decided_by uuid,closed_at timestamptz,
            FOREIGN KEY(organisation_id,member_id,day,shift_version)
                REFERENCES public.schedule_events(organisation_id,member_id,day,version),
            FOREIGN KEY(organisation_id,manager_id) REFERENCES public.memberships(organisation_id,id),
            FOREIGN KEY(organisation_id,year,policy_version) REFERENCES public.leave_policies(organisation_id,year,version),
            CHECK(extract(year FROM day)=year),CHECK(minutes>0 AND minutes<shift_minutes),
            CHECK(finishes-begins=minutes*interval '1 minute'),CHECK((state='pending')=(closed_at IS NULL)),
            CHECK(state NOT IN ('approved','rejected') OR (decided_by IS NOT NULL AND decided_by<>requester)))
    """)
    op.execute(
        "CREATE INDEX partial_employee ON public.partial_leave_requests(organisation_id,year,member_id)"
    )
    op.execute("ALTER TABLE public.partial_leave_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.partial_leave_requests FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.stop_partial_leave() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.partial_leave_requests SET state='cancelled',closed_at=clock_timestamp()
            WHERE organisation_id=OLD.organisation_id AND (member_id=OLD.id OR manager_id=OLD.id)
                AND state='pending' AND begins>clock_timestamp();
            RETURN NULL;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.stop_partial_leave() FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE TRIGGER stop_partial_leave AFTER UPDATE ON public.memberships
        FOR EACH ROW WHEN (OLD.site_epoch<>NEW.site_epoch) EXECUTE FUNCTION public.stop_partial_leave()
    """)
    op.execute("""
        CREATE FUNCTION public.partial_days(org uuid,yr integer,person uuid,status text)
        RETURNS numeric LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT coalesce(sum(used::numeric/shift_minutes),0) FROM (
                SELECT shift_minutes,sum(minutes) used FROM public.partial_leave_requests
                WHERE organisation_id=org AND year=yr AND member_id=person
                    AND (status IS NULL OR state=status)
                    AND (state='approved' OR (state='pending' AND begins>statement_timestamp()))
                GROUP BY shift_minutes
            ) portions
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.partial_days(uuid,integer,uuid,text) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    signature = "(uuid,uuid,text,integer,integer,integer[],integer[],date[],text,date,date,uuid,uuid)"
    op.execute(f"ALTER FUNCTION public.manage_leave{signature} RENAME TO whole_leave")
    op.execute(
        f"REVOKE ALL ON FUNCTION public.whole_leave{signature} FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.manage_leave(sid uuid, org uuid, step text, yr integer, revision integer,
            allowances integer[], workdays integer[], exclusions date[], kind text, first_day date,
            last_day date, ticket uuid, cursor_id uuid) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            result jsonb; person uuid; held numeric; used numeric; annual jsonb;
        BEGIN
            result:=public.whole_leave(sid,org,step,yr,revision,allowances,workdays,exclusions,kind,first_day,last_day,ticket,cursor_id);
            IF result IS NULL THEN RETURN NULL; END IF;
            SELECT m.id INTO person FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                WHERE s.id=sid AND m.organisation_id=org;
            IF step='list' AND result->>'role'='employee' AND result#>'{balances,annual}' IS NOT NULL THEN
                held:=public.partial_days(org,yr,person,'pending');
                used:=public.partial_days(org,yr,person,'approved');
                annual:=result#>'{balances,annual}';
                result:=jsonb_set(result,'{balances,annual}',annual||jsonb_build_object(
                    'approved',round((annual->>'approved')::numeric+used,6),
                    'pending',round((annual->>'pending')::numeric+held,6),
                    'available',round((annual->>'available')::numeric-used-held,6)));
            ELSIF step IN ('submit','configure') THEN
                IF step='submit' AND EXISTS(SELECT FROM public.partial_leave_requests p
                    WHERE p.organisation_id=org AND p.member_id=person
                    AND (p.state='approved' OR (p.state='pending' AND p.begins>statement_timestamp()))
                    AND p.begins<(last_day+1)::timestamp AT TIME ZONE 'UTC'
                    AND p.finishes>first_day::timestamp AT TIME ZONE 'UTC') THEN RAISE SQLSTATE 'P0033'; END IF;
                IF EXISTS(SELECT FROM (SELECT DISTINCT member_id FROM public.partial_leave_requests
                    WHERE organisation_id=org AND year=yr AND (step='configure' OR member_id=person)) p
                    WHERE public.partial_days(org,yr,p.member_id,NULL)+(
                        SELECT coalesce(sum(r.days),0) FROM public.leave_requests r
                        WHERE r.organisation_id=org AND r.year=yr AND r.member_id=p.member_id AND r.category='annual'
                        AND (r.state='approved' OR (r.state='pending' AND r.starts>=(statement_timestamp() AT TIME ZONE 'UTC')::date))
                    )>(SELECT lp.annual FROM public.leave_policies lp WHERE organisation_id=org AND year=yr ORDER BY version DESC LIMIT 1))
                    THEN RAISE SQLSTATE 'P0033'; END IF;
            END IF;
            RETURN result;
        EXCEPTION WHEN SQLSTATE 'P0033' THEN RETURN NULL;
        END $$
    """)
    op.execute(
        f"REVOKE ALL ON FUNCTION public.manage_leave{signature} FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        f"GRANT EXECUTE ON FUNCTION public.manage_leave{signature} TO easehr_mfa"
    )
    op.execute("""
        CREATE FUNCTION public.partial_leave(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            yr integer:=(input->>'year')::integer; info jsonb; viewer public.memberships%ROWTYPE;
            worker public.memberships%ROWTYPE; shift public.schedule_events%ROWTYPE;
            item public.partial_leave_requests%ROWTYPE; policy public.leave_policies%ROWTYPE;
            b timestamptz:=(input->>'begins')::timestamptz; f timestamptz:=(input->>'finishes')::timestamptz;
            chosen date:=(input->>'day')::date; duration integer; total integer; entries jsonb; whole integer;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','submit','approve','reject','withdraw') THEN RETURN NULL; END IF;
            IF step<>'list' THEN PERFORM FROM public.organisations WHERE id=org FOR UPDATE; END IF;
            info:=public.whole_leave(sid,org,'list',yr,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
            IF info IS NULL OR info->>'role' NOT IN ('manager','employee') THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.memberships m JOIN public.login_sessions s ON m.user_id=s.user_id
                WHERE s.id=sid AND m.organisation_id=org AND m.terminated_at IS NULL;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF step='submit' THEN
                IF viewer.role<>'employee' OR chosen IS NULL OR extract(year FROM chosen)<>yr
                    OR b IS NULL OR f IS NULL OR b>=f OR viewer.manager_id IS NULL THEN RETURN NULL; END IF;
                worker:=viewer;
                PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.id=worker.manager_id AND m.role='manager'
                    AND m.user_id<>worker.user_id AND NOT m.suspended AND m.terminated_at IS NULL
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m;
                IF NOT FOUND THEN RETURN NULL; END IF;
            ELSIF step<>'list' THEN
                SELECT * INTO item FROM public.partial_leave_requests WHERE id=(input->>'ticket')::uuid
                    AND organisation_id=org AND year=yr AND state='pending' AND begins>clock_timestamp() FOR UPDATE;
                IF NOT FOUND THEN RETURN NULL; END IF;
                SELECT m.* INTO worker FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.id=item.member_id AND m.role='employee'
                    AND m.user_id=item.requester AND m.manager_id=item.manager_id AND NOT m.suspended
                    AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m;
                IF NOT FOUND OR (step='withdraw' AND viewer.id<>worker.id)
                    OR (step<>'withdraw' AND (viewer.role<>'manager' OR viewer.id<>item.manager_id
                        OR viewer.user_id=item.requester)) THEN RETURN NULL; END IF;
                b:=item.begins; f:=item.finishes; chosen:=item.day;
            END IF;
            IF step IN ('submit','approve') THEN
                SELECT * INTO policy FROM public.leave_policies WHERE organisation_id=org AND year=yr ORDER BY version DESC LIMIT 1;
                IF NOT FOUND OR policy.version IS DISTINCT FROM coalesce(item.policy_version,(input->>'policy_version')::integer)
                    OR NOT (extract(isodow FROM chosen)=ANY(policy.weekdays)) THEN RETURN NULL; END IF;
                SELECT * INTO shift FROM public.schedule_events WHERE organisation_id=org AND member_id=worker.id
                    AND day=chosen ORDER BY version DESC LIMIT 1;
                IF NOT FOUND OR shift.kind NOT IN ('remote','onsite') OR shift.epoch<>worker.site_epoch
                    OR shift.version IS DISTINCT FROM coalesce(item.shift_version,(input->>'shift_version')::integer)
                    OR (step='submit' AND shift.zone IS DISTINCT FROM input->>'zone')
                    OR b<shift.begins OR f>shift.finishes OR b<=clock_timestamp()
                    OR public.is_holiday(org,chosen) OR public.is_holiday(org,((f-interval '1 microsecond') AT TIME ZONE shift.zone)::date)
                    THEN RETURN NULL; END IF;
                IF shift.kind='onsite' AND NOT EXISTS(SELECT FROM public.site_access_events g JOIN public.locations l
                    ON l.organisation_id=org AND l.code=g.code AND l.active AND l.version=g.site_version
                    WHERE g.organisation_id=org AND g.member_id=worker.id AND g.code=shift.site
                    AND g.version=shift.grant_version AND NOT EXISTS(SELECT FROM public.site_access_events newer
                        WHERE newer.organisation_id=org AND newer.member_id=worker.id AND newer.code=g.code
                        AND newer.version>g.version)) THEN RETURN NULL; END IF;
                IF EXISTS(SELECT FROM public.leave_requests r WHERE r.organisation_id=org AND r.member_id=worker.id
                    AND (r.state='approved' OR (r.state='pending' AND r.starts>=(info->>'today')::date))
                    AND r.starts::timestamp AT TIME ZONE 'UTC'<f AND (r.ends+1)::timestamp AT TIME ZONE 'UTC'>b)
                    OR EXISTS(SELECT FROM public.official_duties d WHERE d.organisation_id=org AND d.member_id=worker.id
                        AND d.epoch=worker.site_epoch AND d.state IN ('pending','approved') AND d.begins<f AND d.finishes>b)
                    OR EXISTS(SELECT FROM public.partial_leave_requests p WHERE p.organisation_id=org AND p.member_id=worker.id
                        AND p.id IS DISTINCT FROM item.id AND p.begins<f AND p.finishes>b AND
                        (p.state='approved' OR (p.state='pending' AND p.begins>statement_timestamp())))
                    THEN RETURN NULL; END IF;
                duration:=extract(epoch FROM f-b)/60;
                total:=extract(epoch FROM shift.finishes-shift.begins)/60;
                IF duration<=0 OR duration>=total OR b<>date_trunc('minute',b) OR f<>date_trunc('minute',f) THEN RETURN NULL; END IF;
            END IF;
            IF step='submit' THEN
                IF NOT public.take_verification_slot(sha256(convert_to('leave:'||org::text||worker.id::text,'UTF8')),30,interval '1 day')
                    THEN RETURN NULL; END IF;
                INSERT INTO public.partial_leave_requests(organisation_id,member_id,manager_id,day,year,shift_version,
                    policy_version,begins,finishes,minutes,shift_minutes,requester,state)
                    VALUES(org,worker.id,worker.manager_id,chosen,yr,shift.version,policy.version,b,f,duration,total,worker.user_id,'pending');
                SELECT coalesce(sum(days),0) INTO whole FROM public.leave_requests WHERE organisation_id=org AND member_id=worker.id
                    AND year=yr AND category='annual' AND (state='approved' OR (state='pending' AND starts>=(info->>'today')::date));
                IF whole+public.partial_days(org,yr,worker.id,NULL)>policy.annual THEN RAISE SQLSTATE 'P0033'; END IF;
            ELSIF step<>'list' THEN
                UPDATE public.partial_leave_requests SET state=CASE step WHEN 'approve' THEN 'approved'
                    WHEN 'reject' THEN 'rejected' ELSE 'withdrawn' END,decided_by=viewer.user_id,closed_at=clock_timestamp()
                    WHERE id=item.id AND begins>clock_timestamp();
                IF NOT FOUND THEN RETURN NULL; END IF;
            END IF;
            SELECT coalesce(jsonb_agg(row_data ORDER BY pending DESC,created DESC),'[]'::jsonb) INTO entries FROM (
                SELECT p.created_at created, p.state='pending' AND p.begins>statement_timestamp() pending,
                    jsonb_build_object('ticket',p.id,'employee',m.display_name,'member_id',m.id,
                        'start',to_char(p.begins AT TIME ZONE s.zone,'YYYY-MM-DD HH24:MI'),
                        'end',to_char(p.finishes AT TIME ZONE s.zone,'YYYY-MM-DD HH24:MI'),'zone',s.zone,
                        'minutes',p.minutes,'shift_minutes',p.shift_minutes,
                        'state',CASE WHEN p.state='pending' AND p.begins<=statement_timestamp() THEN 'expired' ELSE p.state END) row_data
                FROM public.partial_leave_requests p JOIN public.memberships m ON m.organisation_id=org AND m.id=p.member_id
                JOIN public.users u ON u.id=m.user_id JOIN public.schedule_events s ON s.organisation_id=org AND s.member_id=m.id
                    AND s.day=p.day AND s.version=p.shift_version
                WHERE p.organisation_id=org AND p.year=yr AND m.user_id=p.requester AND m.role='employee'
                    AND NOT m.suspended AND m.terminated_at IS NULL AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                    AND (m.id=viewer.id OR (viewer.role='manager' AND viewer.id=p.manager_id AND m.manager_id=viewer.id))
                ORDER BY pending DESC,created DESC LIMIT 100
            ) visible;
            RETURN jsonb_build_object('items',entries);
        EXCEPTION WHEN SQLSTATE 'P0033' THEN RETURN NULL;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.partial_leave(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.partial_leave(uuid,uuid,text,jsonb) TO easehr_mfa"
    )
    op.execute(
        "ALTER FUNCTION public.duty_conflict(uuid,uuid,timestamptz,timestamptz,text) RENAME TO calendar_conflict"
    )
    op.execute("""
        CREATE FUNCTION public.duty_conflict(org uuid,target uuid,b timestamptz,f timestamptz,tz text)
        RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.calendar_conflict(org,target,b,f,tz) OR EXISTS(
                SELECT FROM public.partial_leave_requests p WHERE p.organisation_id=org AND p.member_id=target
                AND p.begins<f AND p.finishes>b AND (p.state='approved' OR (p.state='pending' AND p.begins>statement_timestamp())))
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.duty_conflict(uuid,uuid,timestamptz,timestamptz,text) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute(
        "ALTER FUNCTION public.work_schedule(uuid,uuid,text,jsonb) RENAME TO duty_schedule"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.duty_schedule(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.work_schedule(sid uuid,org uuid,step text,input jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            result jsonb; target uuid:=(input->>'member_id')::uuid; days jsonb;
        BEGIN
            IF step IN ('plan','clear') THEN
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
                IF EXISTS(SELECT FROM public.partial_leave_requests p WHERE p.organisation_id=org AND p.member_id=target
                    AND p.day=(input->>'day')::date AND (p.state='approved' OR (p.state='pending' AND p.begins>statement_timestamp())))
                    THEN RETURN NULL; END IF;
            END IF;
            result:=public.duty_schedule(sid,org,step,input);
            IF result IS NULL OR NOT (result ? 'days') THEN RETURN result; END IF;
            IF target IS NULL THEN
                SELECT m.id INTO target FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                    WHERE s.id=sid AND m.organisation_id=org AND m.role='employee';
            END IF;
            SELECT coalesce(jsonb_agg(entry||CASE WHEN blocks IS NULL THEN '{}'::jsonb
                ELSE jsonb_build_object('time_off',blocks) END ORDER BY entry->>'day'),'[]'::jsonb)
                INTO days FROM jsonb_array_elements(result->'days') entry LEFT JOIN LATERAL (
                    SELECT jsonb_agg(jsonb_build_object('start',to_char(p.begins AT TIME ZONE (entry->>'zone'),'YYYY-MM-DD HH24:MI'),
                        'end',to_char(p.finishes AT TIME ZONE (entry->>'zone'),'YYYY-MM-DD HH24:MI'),'minutes',p.minutes)
                        ORDER BY p.begins) blocks FROM public.partial_leave_requests p WHERE p.organisation_id=org
                        AND p.member_id=target AND p.day=(entry->>'day')::date AND p.state='approved'
                        AND p.shift_version=(entry->>'version')::integer
                ) parts ON true;
            RETURN jsonb_set(result,'{days}',days);
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.work_schedule(uuid,uuid,text,jsonb) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("Preserve approved leave with a reviewed forward migration.")
