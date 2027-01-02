import { useEffect, useRef, useState } from "react";
import { ArrowRight, Workflow } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { guidance } from "./recruitment";
import { Button } from "./ui";

const observations = {
  read_application: "New application",
  review_invitation: "Invitation draft",
  choose_time: "Times proposed",
  check_reply: "Reply overdue",
};
const outcomes = {
  pending: "Awaiting HR",
  reviewed: "Review saved",
  hold: "Placed on hold",
  draft: "Draft revised",
  approved: "Invitation approved",
  changed: "Review changed",
  cancelled: "Interview cancelled",
  confirmed: "Time confirmed",
  replaced: "New times requested",
  declined: "Candidate declined",
  replied: "Candidate replied",
};
type HiringHistory = {
  pending: number;
  approvals: number;
  items: {
    title: string;
    seen: string;
    total: number;
    step: keyof typeof observations;
    outcome: keyof typeof outcomes;
  }[];
};

type Briefing = {
  recruitment?: HiringHistory;
  as_of: string;
  reports?: { priority: number; routine: number };
  contracts: { overdue: number; upcoming?: number };
  policies?: {
    blocked: number;
    owner: number;
    security: number;
    waiting: number;
  };
};

function focusPanel(id: string) {
  const heading = document.getElementById(id);
  heading?.focus({ preventScroll: true });
  heading?.scrollIntoView({ block: "center" });
}

function Queue({
  label,
  target,
  children,
}: {
  label: string;
  target: string;
  children: React.ReactNode;
}) {
  return (
    <div className="briefQueue">
      <div>
        <h3>{label}</h3>
        <p>{children}</p>
      </div>
      <button
        className="link"
        onClick={() => focusPanel(target)}
        aria-label={"Go to " + label}
      >
        Review <ArrowRight size={16} aria-hidden />
      </button>
    </div>
  );
}

function HiringLog({ history }: { history: HiringHistory }) {
  return (
    <section aria-label="Recruitment activity" className="hiringLog">
      <Queue label="Recruitment activity" target="vacancy-reviews">
        <b>{history.pending}</b> awaiting HR · <b>{history.approvals}</b>{" "}
        awaiting invitation approval
      </Queue>
      {history.items.length === 0 ? (
        <p>No recruitment observations yet.</p>
      ) : (
        <>
          <small>
            Latest 10 groups by vacancy, signal and outcome. Times show the most
            recent detection in each group.
          </small>
          <ol>
            {history.items.map((event, index) => (
              <li key={index}>
                <strong dir="auto">{event.title}</strong>
                <small>
                  <time dateTime={event.seen}>
                    {new Date(event.seen).toLocaleString()}
                  </time>{" "}
                  · {event.total}{" "}
                  {event.total === 1 ? "application" : "applications"}
                </small>
                <p>
                  {observations[event.step]} →{" "}
                  <strong>{outcomes[event.outcome]}</strong>
                </p>
                <details>
                  <summary>Why the agent flagged this</summary>
                  <p>{guidance[event.step]}</p>
                </details>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

function Summary({ data }: { data: Briefing }) {
  const { reports, contracts, policies } = data;
  const priority = reports?.priority ?? 0;
  const lead = priority
    ? "Check your priority reports first."
    : contracts.overdue
      ? "Follow up on overdue contracts."
      : policies?.blocked
        ? "Resolve policy issues before approval."
        : data.recruitment?.pending
          ? "Review your recruitment queue."
          : reports?.routine
            ? "Review your assigned reports."
            : policies?.owner || policies?.security
              ? "Check who needs to review pending policies."
              : contracts.upcoming
                ? "Plan for upcoming contract end dates."
                : policies?.waiting
                  ? "Policy checks are still pending."
                  : "No items in the queues shown.";
  return (
    <>
      <div className="briefLead">
        <strong>{lead}</strong>
        <small>
          Snapshot taken{" "}
          <time dateTime={data.as_of}>
            {new Date(data.as_of).toLocaleString()}
          </time>
        </small>
      </div>
      {data.recruitment && <HiringLog history={data.recruitment} />}
      {reports && (
        <Queue label="Reports routed to you" target="private-reports">
          <b>{priority}</b> priority · <b>{reports.routine}</b> routine ·
          Awaiting acknowledgement
        </Queue>
      )}
      <Queue label="Contract reminders" target="contract-review">
        <b>{contracts.overdue}</b> overdue
        {contracts.upcoming !== undefined && (
          <>
            {" "}
            · <b>{contracts.upcoming}</b> ending within 30 days
          </>
        )}
      </Queue>
      {policies && (
        <Queue label="Policy recommendations" target="policy-library">
          <b>{policies.blocked}</b> need corrections ·{" "}
          <b>{policies.security}</b> for security review ·{" "}
          <b>{policies.owner}</b> for Root Owner review ·{" "}
          <b>{policies.waiting}</b> awaiting a worker check
        </Queue>
      )}
      <small>
        Counts reflect your access. Refresh to see changes. This view hides
        after one minute.
      </small>
    </>
  );
}

export function AgentActivity({
  company,
  session,
  lock,
}: {
  company: Company;
  session: string;
  lock: () => void;
}) {
  const [data, setData] = useState<Briefing>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const pending = useRef<AbortController | null>(null);
  function hide() {
    pending.current?.abort();
    pending.current = null;
    setData(undefined);
    setBusy(false);
    setError(false);
  }
  useEffect(() => {
    function background() {
      if (document.hidden) hide();
    }
    document.addEventListener("visibilitychange", background);
    window.addEventListener("pagehide", hide);
    return () => {
      pending.current?.abort();
      document.removeEventListener("visibilitychange", background);
      window.removeEventListener("pagehide", hide);
    };
  }, []);
  useEffect(() => {
    if (!data) return;
    const timer = window.setTimeout(hide, 60000);
    return () => window.clearTimeout(timer);
  }, [data]);
  async function load() {
    hide();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    try {
      const response = await companyRequest(
        session,
        "agent-activity",
        { organisation_id: company.id, action: "briefing" },
        controller.signal,
      );
      const result = await response.json();
      if (!result?.contracts || !result.as_of) throw new Error();
      if (!controller.signal.aborted && !document.hidden) setData(result);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof AccessError && err.status === 401) lock();
      else setError(true);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return (
    <section
      className="surface orgPanel agentActivity"
      aria-label="Agent Activity Centre"
    >
      <div className="split">
        <h2>Agent Activity Centre</h2>
        <Workflow size={21} aria-hidden />
      </div>
      {!data && (
        <p>
          Open your morning briefing for {company.name} to see what needs a
          human review.
        </p>
      )}
      <div className="inline">
        <Button onClick={load} disabled={busy}>
          {busy
            ? "Checking queues…"
            : data
              ? "Refresh briefing"
              : "Open morning briefing"}
        </Button>
        {(data || busy) && <Button onClick={hide}>Hide briefing</Button>}
      </div>
      {error && (
        <p role="alert">
          Could not load this briefing. Check your access and sign in again with
          your authenticator.
        </p>
      )}
      <div aria-live="polite">{data && <Summary data={data} />}</div>
    </section>
  );
}
