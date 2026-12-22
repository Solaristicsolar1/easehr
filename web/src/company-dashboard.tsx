import { useEffect, useRef, useState } from "react";
import { CalendarDays, ShieldCheck, Users } from "lucide-react";
import { AccessError } from "./account";
import { companyPost, type Company, type LeaveSummary } from "./company";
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
  company,
  session,
  lock,
  manage,
}: {
  company: Company;
  session: string;
  lock: () => void;
  manage: () => void;
}) {
  const role = leaveRole(company);
  const privileged = company.role !== "employee";
  const canManage =
    (company.role === "hr" && company.scope === "directory") ||
    (["root_owner", "admin"].includes(company.role) &&
      company.scope === "roles");
  return (
    <div className="dashboardDetails">
      {role && (
        <LeavePanel
          key={company.id}
          company={company.id}
          role={role}
          session={session}
          lock={lock}
        />
      )}
      <div className="surface orgPanel">
        <div className="split">
          <h2>{canManage ? "Onboarding" : "Company access"}</h2>
          {canManage ? <ShieldCheck size={20} /> : <Users size={20} />}
        </div>
        {privileged && company.scope === "self" ? (
          <p>
            This session shows your own record. Sign in with one of two
            registered non-syncable keys to see the records your role allows.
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
      <PrivateReports
        key={company.id}
        company={company}
        session={session}
        lock={lock}
      />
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
          five minutes. <a href="/">Go to your account</a> to sign in again.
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
            ? "No direct-report requests this year."
            : "You have no requests this year."}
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
