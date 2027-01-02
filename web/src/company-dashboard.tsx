import { OnboardingAgent } from "./onboarding-agent";
import { AgentActivity } from "./agent-activity";
import { Policies } from "./policies";
import { FileAccess } from "./file-access";
import { VacancyDraft } from "./vacancy-draft";
import { TeamCalendar } from "./team-calendar";
import { PartialLeave } from "./partial-leave";
import { Duties } from "./duties";
import { Schedule } from "./schedule";
import { Geofences } from "./geofences";
import { SiteAccess } from "./site-access";
import { LocationGroups } from "./location-groups";
import { Attendance } from "./attendance";
import { useEffect, useRef, useState } from "react";
import { CalendarDays, ShieldCheck, Users } from "lucide-react";
import { AccessError } from "./account";
import {
  companyPost,
  type Company,
  type ContractNotice,
  type Member,
  type LeaveSummary,
} from "./company";
import { Button } from "./ui";
import { PrivateReports } from "./private-reports";

const leaveTitles = {
  employee: "My time off",
  manager: "Team time off",
  root_owner: "Leave policy",
} as const;

function leaveRole(company: Company): keyof typeof leaveTitles | null {
  if (company.role === "employee") return "employee";
  if (company.role === "manager" && company.scope === "team") return "manager";
  if (company.role === "root_owner" && company.scope === "roles")
    return "root_owner";
  return null;
}

export function CompanyOverview({
  section,
  ownerCheck,
  members,
  company,
  session,
  lock,
  manage,
  review,
}: {
  section?: import("./founder").Section;
  ownerCheck?: "recent" | "expired";
  company: Company;
  session: string;
  lock: () => void;
  manage: () => void;
  members: Member[];
  review: (member: Member) => void;
}) {
  const show = (name: import("./founder").Section) =>
    !section || section === name;
  const expired = ownerCheck === "expired";
  const role = expired ? null : leaveRole(company);
  const privileged = company.role !== "employee";
  const canManage =
    !expired &&
    ((company.role === "hr" && company.scope === "directory") ||
      (["root_owner", "admin"].includes(company.role) &&
        company.scope === "roles"));
  return (
    <div className="dashboardDetails">
      {show("AI Agent Centre") && canManage && company.role !== "admin" && (
        <div
          className="founderSection"
          tabIndex={-1}
          data-founder="AI Agent Centre"
        >
          {company.role === "root_owner" && (
            <OnboardingAgent
              session={session}
              org={company.id}
              lock={lock}
              manage={manage}
            />
          )}
          <AgentActivity
            key={"activity-" + company.id + session + company.role}
            company={company}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {show("Company policies") && (!ownerCheck || ownerCheck === "recent") && (
        <div
          className="founderSection"
          tabIndex={-1}
          data-founder="Company policies"
        >
          <Policies
            members={members}
            key={"policies-" + company.id + session}
            company={company}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {show("Documents") && canManage && company.role === "root_owner" && (
        <div className="founderSection" tabIndex={-1} data-founder="Documents">
          <FileAccess
            key={"files-" + company.id + session}
            company={company}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {show("Recruitment") && canManage && company.role !== "admin" && (
        <div
          className="founderSection"
          tabIndex={-1}
          data-founder="Recruitment"
        >
          <VacancyDraft
            key={"vacancy-" + company.id + session + company.role}
            company={company}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {role === "manager" && (
        <TeamCalendar
          key={"calendar-" + company.id}
          company={company.id}
          session={session}
          lock={lock}
        />
      )}
      {(company.role === "employee" ||
        (company.role === "manager" && company.scope === "team") ||
        (company.role === "hr" && canManage)) && (
        <Duties
          key={"duties-" + company.id}
          company={company}
          members={members}
          session={session}
          lock={lock}
        />
      )}
      {(company.role === "employee" ||
        (company.role === "hr" && canManage)) && (
        <Schedule
          key={"schedule-" + company.id}
          company={company}
          members={members}
          session={session}
          lock={lock}
        />
      )}
      {show("Attendance") && canManage && company.role === "root_owner" && (
        <div className="founderSection" tabIndex={-1} data-founder="Attendance">
          <Geofences
            key={"fences-" + company.id}
            company={company.id}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {show("Attendance") &&
        (company.role === "employee" ||
          (company.role === "manager" && company.scope === "team") ||
          (canManage && company.role !== "admin")) && (
          <SiteAccess
            key={"sites-" + company.id}
            company={company}
            members={members}
            session={session}
            lock={lock}
          />
        )}
      {show("Attendance") && canManage && company.role === "root_owner" && (
        <LocationGroups
          key={"groups-" + company.id}
          company={company.id}
          session={session}
          lock={lock}
        />
      )}
      {show("Attendance") &&
        (company.role === "employee" ||
          (canManage && company.role !== "admin")) && (
          <Attendance
            key={"attendance-" + company.id}
            company={company}
            members={members}
            session={session}
            lock={lock}
          />
        )}
      {show("Employees") && canManage && company.role !== "admin" && (
        <ContractPanel
          key={company.id}
          company={company}
          session={session}
          lock={lock}
          review={review}
        />
      )}
      {show("Leave management") && role && (
        <div
          className="founderSection"
          tabIndex={-1}
          data-founder="Leave management"
        >
          <LeavePanel
            key={company.id}
            company={company.id}
            role={role}
            session={session}
            lock={lock}
          />
        </div>
      )}
      {show("Settings") && (
        <div
          className="surface orgPanel accessPanel"
          data-founder="Settings"
          tabIndex={-1}
        >
          <div className="split">
            <h2>
              {company.role === "root_owner"
                ? "Company settings and invitations"
                : canManage
                  ? "Onboarding"
                  : "Company access"}
            </h2>
            {canManage ? <ShieldCheck size={20} /> : <Users size={20} />}
          </div>
          {expired ? (
            <p>
              Sign in again with your authenticator to manage invitations.{" "}
              <a href="/#security">Open account security</a>
            </p>
          ) : privileged && company.scope === "self" ? (
            <p>
              {company.role === "root_owner" && (
                <strong>You’re the Root Owner of {company.name}. </strong>
              )}
              This session shows your own record. To{" "}
              {company.role === "root_owner"
                ? "manage people and invitations"
                : "use your role’s protected actions"}
              , sign in again. <a href="/#security">Open account security</a>
            </p>
          ) : canManage ? (
            <>
              <p>
                {company.role === "root_owner"
                  ? "Add positions, review proposals and approve invitations."
                  : "Review your proposals and prepare invitations within your role."}
              </p>
              <Button className="solid" onClick={manage}>
                Manage invitations
              </Button>
            </>
          ) : (
            <p>
              {company.scope === "team"
                ? "The directory shows your profile and your direct reports."
                : "The directory shows your own company profile."}
            </p>
          )}
          <details className="companyReference">
            <summary>Company ID</summary>
            <code>{company.id}</code>
          </details>
        </div>
      )}
      {show("Settings") && (
        <PrivateReports
          key={company.id}
          company={company}
          session={session}
          lock={lock}
        />
      )}
    </div>
  );
}

type LeaveState =
  | { status: "loading" | "restricted" | "failed" }
  | { status: "ready"; summary: LeaveSummary };

function LeavePanel({
  company,
  role,
  session,
  lock,
}: {
  company: string;
  role: keyof typeof leaveTitles;
  session: string;
  lock: () => void;
}) {
  const currentYear = new Date().getUTCFullYear();
  const [year, setYear] = useState(currentYear);
  const [reload, setReload] = useState(0);
  const [state, setState] = useState<LeaveState>({ status: "loading" });
  // Keep the callback current without causing repeated requests on parent renders.
  const lockRef = useRef(lock);
  lockRef.current = lock;

  useEffect(() => {
    const controller = new AbortController();
    void companyPost(
      session,
      "leave-summary",
      { organisation_id: company, year },
      controller.signal,
    )
      .then((summary) => {
        if (controller.signal.aborted) return;
        setState(
          summary.role === role
            ? { status: "ready", summary }
            : { status: "restricted" },
        );
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof AccessError && error.status === 401)
          lockRef.current();
        else
          setState({
            status:
              error instanceof AccessError && error.status === 403
                ? "restricted"
                : "failed",
          });
      });
    return () => controller.abort();
  }, [company, role, session, year, reload, lockRef]);

  return (
    <div className="surface orgPanel leaveOverview">
      <div className="split">
        <h2>{leaveTitles[role]}</h2>
        <CalendarDays size={20} />
      </div>
      <label>
        Year
        <select
          value={year}
          onChange={(event) => {
            setState({ status: "loading" });
            setYear(Number(event.target.value));
          }}
        >
          {[currentYear - 1, currentYear, currentYear + 1].map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      </label>
      {state.status === "loading" && (
        <p role="status">Checking leave records…</p>
      )}
      {state.status === "restricted" && (
        <p>
          Leave access needs a current membership and a sign-in from the past
          five minutes. <a href="/#security">Go to your account</a> to sign in
          again.
        </p>
      )}
      {state.status === "failed" && (
        <>
          <p>The leave records didn’t load.</p>
          <Button
            onClick={() => {
              setState({ status: "loading" });
              setReload(reload + 1);
            }}
          >
            Retry
          </Button>
        </>
      )}
      {state.status === "ready" && (
        <>
          <LeaveRecords summary={state.summary} />
          {role !== "root_owner" && state.summary.policy_version !== null && (
            <PartialLeave
              key={company + year}
              company={company}
              session={session}
              year={year}
              manager={role === "manager"}
              version={state.summary.policy_version}
              lock={lock}
              refresh={() => setReload((v) => v + 1)}
            />
          )}
          <a
            href={
              "/companies/leave#" +
              new URLSearchParams({ company, session, year: String(year) })
            }
          >
            {
              {
                employee: "Request or withdraw leave",
                manager: "Review team requests",
                root_owner: "Edit leave policy",
              }[role]
            }
          </a>
        </>
      )}
    </div>
  );
}

function LeaveRecords({ summary }: { summary: LeaveSummary }) {
  if (summary.policy_version === null && summary.requests.length === 0)
    return <p>There is no leave policy for this year.</p>;
  if (summary.role === "root_owner")
    return (
      <p>
        Policy version <strong>{summary.policy_version}</strong> is in effect
        for the selected year.
      </p>
    );
  const requests = [...summary.requests].sort((first, second) => {
    const priority =
      Number(second.state === "pending") - Number(first.state === "pending");
    return priority || first.starts.localeCompare(second.starts);
  });
  return (
    <>
      {summary.annual_available !== null && (
        <p>
          <strong>{summary.annual_available}</strong> annual leave days
          available
        </p>
      )}
      {requests.length === 0 && (
        <p>
          {summary.role === "manager"
            ? "No full-day team requests this year."
            : "You have no full-day requests this year."}
        </p>
      )}
      {requests.length > 0 && (
        <ul className="leaveEntries" aria-label="Leave requests">
          {requests.map((entry, index) => (
            <li key={index}>
              <div>
                {summary.role === "manager" && <b>{entry.employee}</b>}
                <small>
                  {entry.starts} to {entry.ends} · {entry.days}{" "}
                  {entry.days === 1 ? "day" : "days"}
                </small>
              </div>
              <span className="leaveState" data-state={entry.state}>
                {entry.state}
              </span>
            </li>
          ))}
        </ul>
      )}
      {summary.limited && <small>Showing up to 100 requests.</small>}
    </>
  );
}

function ContractPanel({
  company,
  session,
  lock,
  review,
}: {
  company: Company;
  session: string;
  lock: () => void;
  review: (member: Member) => void;
}) {
  const [cursor, setCursor] = useState<ContractNotice>();
  const [refresh, setRefresh] = useState(0);
  const [items, setItems] = useState<ContractNotice[]>();
  const [error, setError] = useState("");
  const lockRef = useRef(lock);
  lockRef.current = lock;
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setItems(undefined);
    void companyPost(
      session,
      "contract-queue",
      {
        organisation_id: company.id,
        after_date: cursor?.ends_on,
        after_member: cursor?.member_id,
      },
      controller.signal,
    )
      .then((result) => {
        if (!controller.signal.aborted) setItems(result.items);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof AccessError && reason.status === 401)
          lockRef.current();
        else
          setError(
            reason instanceof AccessError && reason.status === 403
              ? "Sign in again with your authenticator to review contracts."
              : "Couldn’t load reminders. Try refreshing.",
          );
      });
    return () => controller.abort();
  }, [company.id, session, cursor, refresh]);
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2 id="contract-review" tabIndex={-1}>
          Contract review
        </h2>
        <button
          className="link"
          onClick={() => {
            setCursor(undefined);
            setRefresh((n) => n + 1);
          }}
        >
          Refresh reminders
        </button>
      </div>
      <p>
        {company.role === "hr"
          ? "Review overdue contracts and those ending within 30 days."
          : "Review overdue contracts with HR."}
      </p>
      {error ? (
        <p role="alert">{error}</p>
      ) : !items ? (
        <p role="status">Checking reminders…</p>
      ) : items.length === 0 ? (
        <p>{cursor ? "End of reminders." : "No reminders in the queue."}</p>
      ) : (
        items.map((item) => (
          <button
            key={item.member_id}
            className="orgEntry"
            onClick={() =>
              review({ id: item.member_id, name: item.name, role: "employee" })
            }
          >
            <span>
              <b>{item.name}</b>
              <small>
                {item.stage === "overdue" ? "Overdue" : "Upcoming"} ·{" "}
                {item.ends_on} · Version {item.version}
              </small>
            </span>
            <span>View agreement</span>
          </button>
        ))
      )}
      {items?.length === 50 && (
        <Button onClick={() => setCursor(items.at(-1))}>Next 50</Button>
      )}
      {cursor && (
        <Button onClick={() => setCursor(undefined)}>First page</Button>
      )}
    </section>
  );
}
