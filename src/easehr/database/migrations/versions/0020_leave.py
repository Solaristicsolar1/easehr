"""Annual leave policies, reservations and manager decisions."""

from alembic import op

revision = "0020_leave"
down_revision = "0019_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.leave_policies(
            organisation_id uuid NOT NULL REFERENCES public.organisations(id),
            year integer NOT NULL, version integer NOT NULL,
            annual integer NOT NULL CHECK(annual BETWEEN 0 AND 366),
            sick integer NOT NULL CHECK(sick BETWEEN 0 AND 366),
            parental integer NOT NULL CHECK(parental BETWEEN 0 AND 366),
            weekdays integer[] NOT NULL, holidays date[] NOT NULL,
            author uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organisation_id,year,version))
    """)
    op.execute("""
        CREATE TABLE public.leave_requests(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organisation_id uuid NOT NULL,
            member_id uuid NOT NULL, manager_id uuid NOT NULL CHECK(manager_id<>member_id),
            year integer NOT NULL, version integer NOT NULL,
            category varchar(10) NOT NULL CHECK(category IN ('annual','sick','parental')),
            starts date NOT NULL, ends date NOT NULL CHECK(ends>=starts),
            days integer NOT NULL CHECK(days BETWEEN 1 AND 366),
            state varchar(12) NOT NULL CHECK(state IN ('pending','approved','rejected','withdrawn','cancelled')),
            requester uuid NOT NULL, decided_by uuid, closed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK(extract(year FROM starts)=year AND extract(year FROM ends)=year),
            CHECK((state='pending')=(closed_at IS NULL)),
            CHECK(state NOT IN ('approved','rejected') OR (decided_by IS NOT NULL AND decided_by<>requester)),
            FOREIGN KEY(organisation_id,year,version) REFERENCES public.leave_policies(organisation_id,year,version),
            FOREIGN KEY(organisation_id,member_id) REFERENCES public.memberships(organisation_id,id),
            FOREIGN KEY(organisation_id,manager_id) REFERENCES public.memberships(organisation_id,id))
    """)
    op.execute(
        "CREATE INDEX leave_employee ON public.leave_requests(organisation_id,year,member_id)"
    )
    op.execute(
        "CREATE INDEX leave_manager ON public.leave_requests(organisation_id,year,manager_id)"
    )
    op.execute("ALTER TABLE public.leave_policies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.leave_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON public.leave_policies,public.leave_requests FROM PUBLIC,easehr_runtime,easehr_mfa,easehr_mailer"
    )
    op.execute("""
        CREATE FUNCTION public.stop_leave() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.leave_requests SET state='cancelled',closed_at=clock_timestamp()
            WHERE organisation_id=OLD.organisation_id AND state='pending'
                AND starts>=(clock_timestamp() AT TIME ZONE 'UTC')::date
                AND (member_id=OLD.id OR (manager_id=OLD.id AND
                    (NEW.suspended OR NEW.role<>'manager' OR NEW.user_id<>OLD.user_id)));
            RETURN NULL;
        END $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.stop_leave() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER stop_leave AFTER UPDATE OF manager_id,suspended,role,user_id ON public.memberships
        FOR EACH ROW WHEN (OLD.manager_id IS DISTINCT FROM NEW.manager_id OR OLD.suspended<>NEW.suspended
            OR OLD.role<>NEW.role OR OLD.user_id<>NEW.user_id)
        EXECUTE FUNCTION public.stop_leave()
    """)
    # Authentication already locks the caller's user row. Lock memberships, not other
    # callers' user rows, to avoid a lock cycle between withdrawal and approval.
    # All writers lock the same company row before counting reserved days or changing a policy.
    op.execute("""
        CREATE FUNCTION public.manage_leave(sid uuid, org uuid, step text, yr integer, revision integer,
            allowances integer[], workdays integer[], exclusions date[], kind text, first_day date,
            last_day date, ticket uuid, cursor_id uuid) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            viewer public.memberships%ROWTYPE; policy public.leave_policies%ROWTYPE;
            today date; strong boolean; charge integer; quota integer; used integer;
            result jsonb; entries jsonb; balances jsonb;
        BEGIN
            IF step IS NULL OR step NOT IN ('list','configure','submit','withdraw','approve','reject')
                THEN RETURN NULL; END IF;
            IF step='list' THEN
                PERFORM FROM public.organisations WHERE id=org FOR SHARE;
            ELSE
                PERFORM FROM public.organisations WHERE id=org FOR UPDATE;
            END IF;
            IF NOT FOUND THEN RETURN NULL; END IF;
            today:=(clock_timestamp() AT TIME ZONE 'UTC')::date;
            IF yr IS NULL OR yr NOT BETWEEN extract(year FROM today)-1 AND extract(year FROM today)+1
                OR (step<>'list' AND yr<extract(year FROM today)) THEN RETURN NULL; END IF;
            SELECT m.* INTO viewer FROM public.memberships m JOIN public.login_sessions s ON s.user_id=m.user_id
                JOIN public.users u ON u.id=m.user_id
                WHERE s.id=sid AND m.organisation_id=org AND NOT m.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL
                AND s.created_at>clock_timestamp()-interval '5 minutes'
                AND s.last_seen>clock_timestamp()-interval '15 minutes' FOR SHARE OF m;
            IF NOT FOUND OR viewer.role NOT IN ('employee','manager','root_owner') THEN RETURN NULL; END IF;
            SELECT bound_pair INTO strong FROM public.login_sessions WHERE id=sid;
            IF viewer.role<>'employee' AND strong IS NOT TRUE THEN RETURN NULL; END IF;
            PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                WHERE m.organisation_id=org AND m.role='root_owner' AND NOT m.suspended
                AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO policy FROM public.leave_policies WHERE organisation_id=org AND year=yr
                ORDER BY version DESC LIMIT 1;
            IF step='configure' AND viewer.role='root_owner' THEN
                IF revision IS DISTINCT FROM coalesce(policy.version,0) OR allowances IS NULL
                    OR array_ndims(allowances) IS DISTINCT FROM 1 OR cardinality(allowances)<>3
                    OR workdays IS NULL OR cardinality(workdays) NOT BETWEEN 1 AND 7
                    OR exclusions IS NULL OR cardinality(exclusions)>366
                    OR (SELECT count(DISTINCT d) FROM unnest(workdays) d WHERE d BETWEEN 1 AND 7)<>cardinality(workdays)
                    OR (SELECT count(DISTINCT d) FROM unnest(exclusions) d WHERE extract(year FROM d)=yr)<>cardinality(exclusions)
                    OR EXISTS(SELECT FROM unnest(allowances) d WHERE d IS NULL OR d NOT BETWEEN 0 AND 366)
                    THEN RETURN NULL; END IF;
                IF EXISTS(SELECT FROM public.leave_requests r WHERE organisation_id=org AND year=yr
                    AND (state='approved' OR (state='pending' AND starts>=today))
                    GROUP BY member_id,category HAVING sum(days)>CASE category
                        WHEN 'annual' THEN allowances[1] WHEN 'sick' THEN allowances[2] ELSE allowances[3] END)
                    THEN RETURN NULL; END IF;
                INSERT INTO public.leave_policies(organisation_id,year,version,annual,sick,parental,weekdays,holidays,author)
                    VALUES(org,yr,revision+1,allowances[1],allowances[2],allowances[3],workdays,exclusions,viewer.user_id);
                result:=jsonb_build_object('version',revision+1);
            ELSIF step='list' THEN
                IF viewer.role='employee' AND policy.version IS NOT NULL THEN
                    SELECT jsonb_object_agg(k,jsonb_build_object('allowance',n,'approved',totals.taken,
                        'pending',totals.held,'available',n-totals.taken-totals.held)) INTO balances
                    FROM (VALUES('annual',policy.annual),('sick',policy.sick),('parental',policy.parental)) v(k,n)
                    CROSS JOIN LATERAL (SELECT coalesce(sum(days) FILTER(WHERE state='approved'),0) taken,
                        coalesce(sum(days) FILTER(WHERE state='pending' AND starts>=today),0) held
                        FROM public.leave_requests WHERE organisation_id=org AND year=yr
                        AND member_id=viewer.id AND category=k) totals;
                END IF;
                SELECT coalesce(jsonb_agg(entry ORDER BY rid),'[]'::jsonb) INTO entries FROM (
                    SELECT r.id rid,jsonb_strip_nulls(jsonb_build_object('id',r.id,'employee',m.display_name,'member_id',m.id,
                        'category',CASE WHEN viewer.role='employee' THEN r.category END,
                        'starts',r.starts,'ends',r.ends,'days',r.days,'version',r.version,
                        'state',CASE WHEN r.state='pending' AND r.starts<today THEN 'expired' ELSE r.state END,
                        'created_at',r.created_at,'closed_at',r.closed_at)) entry
                    FROM public.leave_requests r JOIN public.memberships m
                        ON m.organisation_id=r.organisation_id AND m.id=r.member_id
                    JOIN public.users u ON u.id=m.user_id
                    WHERE r.organisation_id=org AND r.year=yr AND r.requester=m.user_id
                        AND (cursor_id IS NULL OR r.id>cursor_id)
                        AND ((viewer.role='employee' AND r.member_id=viewer.id) OR
                            (viewer.role='manager' AND r.manager_id=viewer.id AND m.manager_id=viewer.id
                            AND m.role='employee' AND NOT m.suspended AND u.disabled_at IS NULL
                            AND u.email_verified_at IS NOT NULL AND r.requester<>viewer.user_id))
                    ORDER BY r.id LIMIT 100) page;
                RETURN jsonb_build_object('role',viewer.role,'today',today,'balances',balances,'requests',entries,
                    'policy',CASE WHEN policy.version IS NOT NULL THEN to_jsonb(policy)-'author'-'organisation_id' END);
            ELSIF step='submit' AND viewer.role='employee' THEN
                IF policy.version IS NULL OR revision IS DISTINCT FROM policy.version
                    OR kind IS NULL OR kind NOT IN ('annual','sick','parental')
                    OR first_day IS NULL OR last_day IS NULL OR first_day<today OR first_day>last_day
                    OR extract(year FROM first_day)<>yr OR extract(year FROM last_day)<>yr THEN RETURN NULL; END IF;
                PERFORM FROM public.memberships m JOIN public.users u ON u.id=m.user_id
                    WHERE m.organisation_id=org AND m.id=viewer.manager_id AND m.role='manager'
                    AND m.user_id<>viewer.user_id AND NOT m.suspended AND u.disabled_at IS NULL
                    AND u.email_verified_at IS NOT NULL FOR SHARE OF m;
                IF NOT FOUND THEN RETURN NULL; END IF;
                SELECT count(*) INTO charge FROM generate_series(0,last_day-first_day) d
                    WHERE extract(isodow FROM first_day+d)=ANY(policy.weekdays)
                    AND NOT (first_day+d=ANY(policy.holidays));
                IF charge=0 OR EXISTS(SELECT FROM public.leave_requests WHERE organisation_id=org
                    AND member_id=viewer.id AND state IN ('pending','approved') AND starts<=last_day AND ends>=first_day
                    AND (state='approved' OR starts>=today)) THEN RETURN NULL; END IF;
                quota:=CASE kind WHEN 'annual' THEN policy.annual WHEN 'sick' THEN policy.sick ELSE policy.parental END;
                SELECT coalesce(sum(days),0) INTO used FROM public.leave_requests WHERE organisation_id=org
                    AND member_id=viewer.id AND year=yr AND category=kind
                    AND (state='approved' OR (state='pending' AND starts>=today));
                IF used+charge>quota OR NOT public.take_verification_slot(
                    sha256(convert_to('leave:'||org::text||viewer.id::text,'UTF8')),30,interval '1 day')
                    THEN RETURN NULL; END IF;
                INSERT INTO public.leave_requests(organisation_id,member_id,manager_id,year,version,
                    category,starts,ends,days,state,requester)
                    VALUES(org,viewer.id,viewer.manager_id,yr,revision,kind,first_day,last_day,charge,'pending',viewer.user_id)
                    RETURNING id INTO ticket;
                result:=jsonb_build_object('id',ticket,'days',charge);
            ELSIF step='withdraw' AND viewer.role='employee' THEN
                UPDATE public.leave_requests SET state='withdrawn',decided_by=viewer.user_id,closed_at=clock_timestamp()
                    WHERE organisation_id=org AND id=ticket AND year=yr AND state='pending' AND starts>=today
                    AND member_id=viewer.id AND requester=viewer.user_id;
                IF NOT FOUND THEN RETURN NULL; END IF;
                result:=jsonb_build_object('id',ticket);
            ELSIF step IN ('approve','reject') AND viewer.role='manager' THEN
                PERFORM FROM public.leave_requests r JOIN public.memberships m
                    ON m.organisation_id=r.organisation_id AND m.id=r.member_id
                    JOIN public.users u ON u.id=m.user_id
                    WHERE r.organisation_id=org AND r.id=ticket AND r.year=yr AND r.state='pending'
                    AND r.starts>=today AND r.manager_id=viewer.id AND m.manager_id=viewer.id
                    AND m.role='employee' AND NOT m.suspended AND m.user_id=r.requester AND m.user_id<>viewer.user_id
                    AND u.disabled_at IS NULL AND u.email_verified_at IS NOT NULL FOR SHARE OF m;
                IF NOT FOUND THEN RETURN NULL; END IF;
                UPDATE public.leave_requests SET state=CASE WHEN step='approve' THEN 'approved' ELSE 'rejected' END,
                    decided_by=viewer.user_id,closed_at=clock_timestamp()
                    WHERE organisation_id=org AND id=ticket AND state='pending' AND starts>=today;
                IF NOT FOUND THEN RETURN NULL; END IF;
                result:=jsonb_build_object('id',ticket);
            ELSE RETURN NULL; END IF;
            INSERT INTO public.company_events(actor,organisation_id,action,allowed)
                VALUES(viewer.user_id,org,'leave_'||step,true);
            RETURN result;
        END $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION public.manage_leave(uuid,uuid,text,integer,integer,integer[],integer[],date[],text,date,date,uuid,uuid) FROM PUBLIC,easehr_runtime,easehr_mailer"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.manage_leave(uuid,uuid,text,integer,integer,integer[],integer[],date[],text,date,date,uuid,uuid) TO easehr_mfa"
    )


def downgrade() -> None:
    raise RuntimeError("A downgrade would destroy leave decisions and policy history.")
