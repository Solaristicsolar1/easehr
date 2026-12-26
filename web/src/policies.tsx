import { PolicySearch } from "./policy-search";
import { useEffect, useState } from "react";
import { BookOpen } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company, type Member } from "./company";
import { Button } from "./ui";

type Impact = {
  file: string;
  baseline: number | null;
  counts: { joining: number; staying: number; leaving: number };
  changes: {
    old_line: number;
    new_line: number;
    removed: string[];
    added: string[];
  }[];
  checks: string[];
  suggestion: string | null;
};

function ImpactReview({
  impact,
  draft,
  current,
}: {
  impact: Impact;
  draft: Version;
  current?: Version;
}) {
  const { joining, staying, leaving } = impact.counts;
  const dates = (row: Version) =>
    (row.starts_on || "On approval") + " → " + (row.expires_on || "No expiry");
  const previous = current
    ? [current.content.title, describe(current.audience), dates(current)]
    : [];
  const proposed = [
    draft.content.title,
    describe(draft.audience),
    dates(draft),
  ];
  return (
    <section className="impactReview" aria-label="Policy impact">
      <h4>
        {current
          ? "Current v" + current.version + " → Proposed v" + draft.version
          : "Proposed v" + draft.version + " · No current policy"}
      </h4>
      <p>
        <strong>{joining + staying} employees would be covered</strong>
      </p>
      <p>
        {joining} newly covered · {staying} still covered · {leaving} losing
        coverage
      </p>
      <p className="policyMeta">
        Based on active employee profiles today. Check again before a future
        start date.
      </p>
      {["Title", "Audience", "Dates (UTC)"].map(
        (label, i) =>
          previous[i] !== proposed[i] && (
            <div key={label}>
              <h5>{label}</h5>
              {current && <p>Current · {previous[i]}</p>}
              <p>Proposed · {proposed[i]}</p>
            </div>
          ),
      )}
      <h5>Wording</h5>
      {!impact.changes.length && <p>No wording changes.</p>}
      {impact.changes.map((change, i) => (
        <div key={i}>
          {!!change.removed.length && (
            <p>
              Removed from line {change.old_line}
              <del dir="auto">{change.removed.join("\n") || "Blank line"}</del>
            </p>
          )}
          {!!change.added.length && (
            <p>
              Added at line {change.new_line}
              <ins dir="auto">{change.added.join("\n") || "Blank line"}</ins>
            </p>
          )}
        </div>
      ))}
      <h5>Before approval</h5>
      <ul>
        {impact.checks.map((check) => (
          <li key={check}>{check}</li>
        ))}
      </ul>
      {impact.suggestion && (
        <p className="policyAnswer">
          <strong>Local AI suggestion</strong>
          <br />
          {impact.suggestion}
        </p>
      )}
    </section>
  );
}

const labels = {
  pending: "Awaiting review",
  approved: "Current",
  scheduled: "Scheduled",
  cancelled: "Schedule cancelled",
  expired: "Expired",
  returned: "Returned to HR",
  superseded: "Replaced",
  withdrawn: "Withdrawn",
};
const fields = {
  topic: "Topic code",
  department: "Department",
  relationship: "Worker type",
  term: "Agreement term",
  country: "Country code",
  jurisdiction: "Jurisdiction code",
  site: "Work site code",
  arrangement: "Work arrangement",
};
type Key = keyof typeof fields;
type Audience = Partial<Record<Key, string>>;
const choices: Partial<Record<Key, string[]>> = {
  relationship: ["employee", "contractor", "agency"],
  term: ["open", "fixed", "project"],
  arrangement: ["onsite", "hybrid", "remote", "field"],
};
const keys = Object.keys(fields) as Key[];
function readFields(form: FormData) {
  return Object.fromEntries(
    keys.flatMap((k) => {
      const value = String(form.get(k) || "").trim();
      return value ? [[k, value]] : [];
    }),
  );
}
function describe(a: Audience) {
  return [
    a.topic && "Topic " + a.topic,
    keys
      .filter((k) => k !== "topic" && a[k])
      .map((k) => fields[k] + " · " + a[k])
      .join(" / ") || "Company-wide",
  ]
    .filter(Boolean)
    .join(" — ");
}
function Criteria({
  values = {},
  profile = false,
}: {
  values?: Audience;
  profile?: boolean;
}) {
  return (
    <div className="policyDates">
      {keys.map((k) => {
        if (
          profile &&
          ["topic", "relationship", "term", "department"].includes(k)
        )
          return null;
        const options = choices[k];
        return (
          <label key={k}>
            {fields[k]}
            {options ? (
              <select name={k} defaultValue={values[k] || ""}>
                <option value="">{profile ? "Unassigned" : "Any"}</option>
                {options.map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </select>
            ) : (
              <input
                name={k}
                defaultValue={values[k]}
                maxLength={k === "department" ? 80 : k === "country" ? 2 : 32}
                pattern={
                  k === "department"
                    ? ".*\\S.*"
                    : k === "country"
                      ? "[A-Z]{2}"
                      : "[A-Z0-9][A-Z0-9_\\-]{0,31}"
                }
                title={
                  k === "country"
                    ? "Two uppercase letters, such as NG"
                    : k === "department"
                      ? "Use the exact department name"
                      : "Use uppercase letters, numbers, underscores or hyphens"
                }
              />
            )}
          </label>
        );
      })}
    </div>
  );
}
const routes = {
  owner: "Root Owner only",
  security: "Security reviewer, then Root Owner",
  urgent: "Security reviewer, then Root Owner with emergency option",
};
type Route = keyof typeof routes;
type Receipt = {
  id: string;
  name: string;
  number: string | null;
  paused: boolean;
  acknowledged_at: string | null;
};
const recommendations = {
  dates:
    "The proposed dates have passed. Return this draft to HR for new dates.",
  overlap:
    "Another policy overlaps this one. Ask HR to check the audience and dates.",
  signer:
    "The previous reviewer no longer qualifies. Return this draft for a fresh review.",
  security:
    "An independent security reviewer needs to check this draft before the Root Owner decides.",
  owner:
    "The Root Owner should check the impact before deciding whether to publish.",
};
type Version = {
  supervisor?: { next: keyof typeof recommendations; at: string } | null;
  acknowledged_at?: string | null;
  review_route?: Route;
  endorsed_at?: string;
  emergency_available?: boolean;
  emergency_reason?: string;
  incident?: string;
  audience: Audience;
  conflict: boolean;
  policy_id: string;
  file_id: string;
  version: number;
  status: keyof typeof labels;
  starts_on: string | null;
  expires_on: string | null;
  restored_from: number | null;
  replaced_at: string | null;
  submitted_at: string;
  decided_at: string | null;
  withdrawn_at: string | null;
  content: { title: string; body: string };
};
type Decision =
  | "decline"
  | "endorse"
  | "emergency"
  | "approve"
  | "return"
  | "withdraw"
  | "cancel";
const decisions = {
  endorse: "Send to Root Owner",
  decline: "Return to HR",
  emergency: "Approve emergency notice",
  approve: "Approve for everyone",
  return: "Return to HR",
  withdraw: "Withdraw policy",
  cancel: "Cancel schedule",
};

export function Policies({
  company,
  members,
  session,
  lock,
}: {
  company: Company;
  members: Member[];
  session: string;
  lock: () => void;
}) {
  const [profile, setProfile] = useState<{
    id: string;
    version: number;
    facts: Audience;
    epoch: string;
  }>();
  const [workflow, setWorkflow] = useState<{ route: Route; version: number }>();
  const [semanticAvailable, setSemanticAvailable] = useState(false);
  const [canAnswer, setCanAnswer] = useState(false);
  const [canSearch, setCanSearch] = useState(false);
  const [searching, setSearching] = useState(false);
  const [canReview, setCanReview] = useState(false);
  const [queue, setQueue] = useState(false);
  const [pending, setPending] = useState(0);
  const [paused, setPaused] = useState(false);
  const [reading, setReading] = useState<string>();
  const [report, setReport] = useState<{
    file: string;
    people: Receipt[];
    next: string | null;
  }>();
  const [items, setItems] = useState<Version[]>();
  const [impact, setImpact] = useState<Impact>();
  const [history, setHistory] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState<Version | null>();
  const [decision, setDecision] = useState<{
    action: Decision;
    item: Version;
  }>();
  const [restore, setRestore] = useState(false);
  const latest = history ? items?.[0] : undefined;
  const canSubmit =
    company.role === "hr" &&
    latest &&
    latest.version < 50 &&
    latest.status !== "pending" &&
    latest.status !== "scheduled";
  const hr = company.role === "hr";
  const owner = company.role === "root_owner";
  const employee = company.role === "employee";
  useEffect(() => {
    if (!employee || items || busy) return;
    const controller = new AbortController();
    companyRequest(
      session,
      "policies",
      { organisation_id: company.id, action: "reminders" },
      controller.signal,
    )
      .then((response) => response.json())
      .then((data) => {
        if (!controller.signal.aborted) setPending(data.pending);
      })
      .catch(() => {
        if (!controller.signal.aborted) setPending(0);
      });
    return () => controller.abort();
  }, [employee, company.id, session, items, busy]);
  async function request(action: string, fields: Record<string, unknown> = {}) {
    setImpact(undefined);
    setReading(undefined);
    setReport(undefined);
    setPending(0);
    setBusy(true);
    setProfile(undefined);
    setNotice("");
    setDecision(undefined);
    try {
      const response = await companyRequest(session, "policies", {
        organisation_id: company.id,
        action,
        ...fields,
      });
      const data = await response.json();
      if (action === "impact") {
        setImpact({ ...data, file: fields.file_id });
        setNotice("Impact review ready. No policy changes made.");
        return;
      }
      if (action === "receipts") {
        setReport({
          file: String(fields.file_id),
          people: data.people,
          next: data.next,
        });
        return;
      }
      if (action === "profile" || action === "assign") {
        setProfile({
          id: (fields as { member_id: string }).member_id,
          version: data.version,
          facts: data.facts,
          epoch: data.epoch,
        });
        if (action === "assign")
          setNotice("Policy details saved. Access changes on the next read.");
        return;
      }
      if (!Array.isArray(data.items)) throw new Error();
      setPending(data.pending ?? 0);
      setPaused(Boolean(data.paused));
      if (action === "acknowledge")
        setNotice("Acknowledgement saved for this version.");
      setWorkflow(data.workflow);
      setCanReview(data.can_review);
      setCanAnswer(data.can_answer === true);
      setCanSearch(data.can_search === true);
      setSemanticAvailable(data.can_search_semantically === true);
      setQueue(action === "queue");
      setItems(
        ["decline", "endorse"].includes(action) ? undefined : data.items,
      );
      setHistory(
        !["list", "workflow", "queue", "acknowledge"].includes(action),
      );
      if (action === "workflow") setNotice("Approval route saved.");
      if (action === "endorse")
        setNotice("Sent to the Root Owner. The policy is still private.");
      if (action === "decline") setNotice("Returned to HR for revision.");
      if (action === "emergency")
        setNotice(
          "Emergency notice published. The incident reference is in the review history.",
        );
      setDraft(undefined);
      if (action === "cancel")
        setNotice(
          "Schedule cancelled. Refresh the library to see current policies.",
        );
      if (action === "submit" || action === "restore")
        setNotice("Submitted for review.");
      if (action === "approve")
        setNotice(
          data.items[0]?.status === "scheduled"
            ? "Approved for the scheduled start date."
            : "Approved. Eligible readers can open this version.",
        );
      if (action === "return") setNotice("Returned to HR for revision.");
      if (action === "withdraw")
        setNotice("Withdrawn from the employee library.");
    } catch (e) {
      setItems(undefined);
      setDraft(undefined);
      setHistory(false);
      if (e instanceof AccessError && e.status === 401) lock();
      else
        setNotice(
          action === "workflow"
            ? "Finish or return all pending reviews before changing the route. Refresh to check the current settings."
            : "Could not confirm changes. Check employee details, site and department spelling, policy access, dates and whether a newer version exists. Sign in again if your passkey session is over five minutes old.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      className="surface orgPanel policyLibrary"
      aria-label="Policy library"
    >
      <div className="split">
        <h2 id="policy-library" tabIndex={-1}>
          Policy library
        </h2>
        <BookOpen size={20} aria-hidden />
      </div>
      <p>
        {hr
          ? "Choose who a policy covers and submit it for the Root Owner to review."
          : owner
            ? "Review HR submissions and manage current policies."
            : "Read the current policies approved for you."}
      </p>
      {employee && pending > 0 && (
        <p role="status" className="policyPrompt">
          <strong>
            {pending === 1
              ? "1 policy needs your acknowledgement"
              : pending + " policies need your acknowledgement"}
          </strong>
          <br />
          Review each current version when you’re ready.
        </p>
      )}
      <fieldset disabled={busy} aria-busy={busy}>
        {searching ? (
          <PolicySearch
            canAnswer={canAnswer}
            semanticAvailable={semanticAvailable}
            org={company.id}
            session={session}
            lock={lock}
            close={() => {
              setSearching(false);
              void request("list");
            }}
          />
        ) : draft !== undefined ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              const dates = {
                starts_on: form.get("starts_on") || null,
                expires_on: form.get("expires_on") || null,
              };
              const today = new Date().toISOString().slice(0, 10);
              if (dates.starts_on && String(dates.starts_on) < today) {
                setNotice("Choose today or a later start date in UTC.");
                return;
              }
              if (
                dates.expires_on &&
                String(dates.expires_on) <= String(dates.starts_on || today)
              ) {
                setNotice(
                  "Choose an expiry date after the start date or after today.",
                );
                return;
              }
              if (restore && draft && latest) {
                void request("restore", {
                  policy_id: draft.policy_id,
                  version: latest.version + 1,
                  restored_from: draft.version,
                  ...dates,
                });
                return;
              }
              const audience = readFields(form);
              if (audience.jurisdiction && !audience.country) {
                setNotice("Enter a country for this jurisdiction.");
                return;
              }
              void request("submit", {
                audience,
                ...dates,
                policy_id: draft?.policy_id,
                version: (draft?.version ?? 0) + 1,
                content: { title: form.get("title"), body: form.get("body") },
              });
            }}
          >
            <strong>Version {draft && latest ? latest.version + 1 : 1}</strong>
            <p>
              Practice only. Use fictional text and leave out personal
              information.
            </p>
            {restore && draft && (
              <p>
                Restoring version {draft.version} with the same wording. Choose
                new dates and submit it for review.
              </p>
            )}
            <label>
              Policy title
              <input
                required
                maxLength={120}
                name="title"
                readOnly={restore}
                defaultValue={draft?.content.title}
                pattern=".*\S.*"
              />
            </label>
            <label>
              Policy text
              <textarea
                required
                rows={7}
                name="body"
                maxLength={4000}
                readOnly={restore}
                defaultValue={draft?.content.body}
              />
            </label>
            {restore && draft ? (
              <p>{describe(draft.audience)}</p>
            ) : (
              <>
                <h3>Who can read this?</h3>
                <p>
                  Every filled rule must match. Leave all rules blank for
                  everyone. Use the same topic code for related policies to
                  check for overlap. A topic alone covers everyone.
                </p>
                <Criteria values={draft?.audience} />
              </>
            )}
            <div className="policyDates">
              <label>
                Start date (UTC)
                <input name="starts_on" type="date" />
              </label>
              <label>
                Expiry date (UTC)
                <input name="expires_on" type="date" />
              </label>
            </div>
            <p>
              Leave dates blank to start on approval and continue until replaced
              or withdrawn. Future dates take effect at midnight UTC. Expiry is
              the first day the policy no longer applies.
            </p>
            <Button type="submit" className="solid">
              Submit for review
            </Button>
            <Button onClick={() => setDraft(undefined)}>Cancel draft</Button>
          </form>
        ) : !items ? (
          <Button onClick={() => request("list")}>Open policy library</Button>
        ) : (
          <>
            <div className="split">
              <button
                className="link"
                type="button"
                onClick={() => request("list")}
              >
                {history || queue ? "All policies" : "Refresh policies"}
              </button>
              <button
                className="link"
                type="button"
                onClick={() => {
                  setItems(undefined);
                  setReading(undefined);
                  setReport(undefined);
                  setNotice("");
                  setDecision(undefined);
                }}
              >
                Close library
              </button>
            </div>
            {canSearch && !history && !queue && (
              <Button
                onClick={() => {
                  setNotice("");
                  setReport(undefined);
                  setProfile(undefined);
                  setReading(undefined);
                  setSearching(true);
                }}
              >
                Search policies
              </Button>
            )}
            {canReview && !queue && (
              <Button onClick={() => request("queue")}>
                Review pending policies
              </Button>
            )}
            {queue && <h3>Security review</h3>}
            {workflow && !history && (
              <p>Approval route · {routes[workflow.route]}</p>
            )}
            {owner && workflow && !history && (
              <details className="policyItem">
                <summary>Change approval route</summary>
                <form
                  key={workflow.version}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void request("workflow", {
                      version: workflow.version,
                      route: new FormData(e.currentTarget).get("route"),
                    });
                  }}
                >
                  <label>
                    Required reviewers
                    <select name="route" defaultValue={workflow.route}>
                      <option value="owner">Root Owner only</option>
                      <option value="security">Security then owner</option>
                      <option value="urgent">
                        Security then owner + emergency
                      </option>
                    </select>
                  </label>
                  <p>
                    Finish pending reviews first. Security reviewers can read
                    pending drafts. The emergency option lets the owner skip
                    security review for a new notice starting now and expiring
                    within seven days. A reason and incident reference are
                    required.
                  </p>
                  <Button type="submit">Save approval route</Button>
                </form>
              </details>
            )}
            {hr && !history && (
              <Button
                className="solid"
                onClick={() => {
                  setNotice("");
                  setRestore(false);
                  setDraft(null);
                }}
              >
                New policy
              </Button>
            )}
            {hr && !history && (
              <details className="policyItem">
                <summary>Employee policy details</summary>
                <p>
                  Use the assigned work site, even if attendance is off. Use two
                  letters for country (NG) and a local code for jurisdiction
                  (NG-LA). Clearing a field removes that match.
                </p>
                <label>
                  Choose employee
                  <select
                    value={profile?.id || ""}
                    onChange={(e) =>
                      e.target.value
                        ? void request("profile", { member_id: e.target.value })
                        : setProfile(undefined)
                    }
                  >
                    <option value="">Select a person</option>
                    {members
                      .filter((m) => !m.role || m.role === "employee")
                      .map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name} · {m.id}
                        </option>
                      ))}
                  </select>
                </label>
                {profile && (
                  <form
                    key={profile.id + profile.version}
                    onSubmit={(e) => {
                      e.preventDefault();
                      const facts = readFields(new FormData(e.currentTarget));
                      if (facts.jurisdiction && !facts.country) {
                        setNotice("Enter a country for this jurisdiction.");
                        return;
                      }
                      void request("assign", {
                        member_id: profile.id,
                        version: profile.version,
                        epoch: profile.epoch,
                        facts,
                      });
                    }}
                  >
                    <Criteria profile values={profile.facts} />
                    <Button type="submit">Save policy details</Button>
                  </form>
                )}
              </details>
            )}
            {items.length === 0 && (
              <p>
                {queue
                  ? "No policies awaiting security review."
                  : owner || hr
                    ? "No policies submitted yet."
                    : "No current policies."}
              </p>
            )}
            {items.map((item, index) => {
              const { policy_id, version, file_id, status, content } = item;
              const label = (action: Decision) =>
                action === "approve" &&
                keys.some((k) => k !== "topic" && item.audience[k])
                  ? "Approve for matching readers"
                  : decisions[action];
              const waiting =
                item.review_route &&
                item.review_route !== "owner" &&
                !item.endorsed_at;
              const actions: Decision[] = queue
                ? item.conflict
                  ? ["decline"]
                  : ["endorse", "decline"]
                : status === "pending"
                  ? item.conflict
                    ? ["return"]
                    : waiting
                      ? item.emergency_available
                        ? ["emergency", "return"]
                        : ["return"]
                      : ["approve", "return"]
                  : status === "approved"
                    ? ["withdraw"]
                    : status === "scheduled"
                      ? ["cancel"]
                      : [];
              const date =
                item.withdrawn_at ?? item.decided_at ?? item.submitted_at;
              return (
                <article className="policyItem" key={file_id}>
                  <h3>{content.title}</h3>
                  <p className="policyMeta">
                    <strong>{labels[status]}</strong> · v{version} ·{" "}
                    {new Date(date).toLocaleDateString()}
                  </p>
                  <p>{describe(item.audience)}</p>
                  {item.supervisor !== undefined ? (
                    <div className="policyAnswer">
                      <strong>Policy supervisor</strong>
                      {item.supervisor ? (
                        <>
                          <p>{recommendations[item.supervisor.next]}</p>
                          <small>
                            Recommendation updated{" "}
                            <time dateTime={item.supervisor.at}>
                              {new Date(item.supervisor.at).toLocaleString()}
                            </time>
                          </small>
                        </>
                      ) : (
                        <p>
                          Awaiting a local worker check. Refresh the library or
                          continue with manual review.
                        </p>
                      )}
                    </div>
                  ) : (
                    item.review_route &&
                    status === "pending" && (
                      <p>
                        {waiting
                          ? "Waiting for security review"
                          : "Ready for Root Owner review"}
                      </p>
                    )
                  )}
                  {item.endorsed_at && (
                    <p>
                      Security review completed ·{" "}
                      {new Date(item.endorsed_at).toLocaleString()}
                    </p>
                  )}
                  {item.emergency_reason && (
                    <p>
                      Emergency approval · {item.emergency_reason} ·{" "}
                      {item.incident}
                    </p>
                  )}
                  {item.conflict && (
                    <p role="alert">
                      Approval blocked. Another policy on this topic could cover
                      the same people on the same dates. Return this version to
                      HR for review.
                    </p>
                  )}
                  <p className="policyWindow">
                    {item.starts_on
                      ? "Starts " + item.starts_on
                      : "Starts on approval"}
                    {item.expires_on && " · Expires " + item.expires_on}
                    {item.replaced_at &&
                      (status === "approved"
                        ? " · Replacement due "
                        : " · Replaced ") +
                        new Date(item.replaced_at).toISOString().slice(0, 10)}
                    {(item.starts_on || item.expires_on || item.replaced_at) &&
                      " (UTC)"}
                    {item.restored_from &&
                      " · Restored from v" + item.restored_from}
                  </p>
                  {history && (owner || hr) && status === "pending" && (
                    <>
                      <Button
                        disabled={busy}
                        onClick={() =>
                          request("impact", { policy_id, version, file_id })
                        }
                      >
                        {impact?.file === file_id
                          ? "Refresh impact"
                          : "Review impact"}
                      </Button>
                      {impact?.file === file_id && (
                        <ImpactReview
                          impact={impact}
                          draft={item}
                          current={items.find(
                            (v) => v.version === impact.baseline,
                          )}
                        />
                      )}
                    </>
                  )}
                  {history || (!owner && !hr) ? (
                    <p className="reportBody" dir="auto">
                      {content.body}
                    </p>
                  ) : (
                    <Button onClick={() => request("history", { policy_id })}>
                      View versions
                    </Button>
                  )}
                  {employee && item.acknowledged_at && (
                    <p className="policyMeta">
                      Acknowledged ·{" "}
                      {new Date(item.acknowledged_at).toLocaleString()}
                    </p>
                  )}
                  {employee &&
                    !paused &&
                    item.acknowledged_at === null &&
                    (reading === file_id ? (
                      <div className="policyConfirm">
                        <p>
                          I confirm I have read version {version} of “
                          {content.title}”. This records my account and the
                          time.
                        </p>
                        <Button
                          className="solid"
                          onClick={() =>
                            request("acknowledge", {
                              policy_id,
                              version,
                              file_id,
                            })
                          }
                        >
                          Confirm acknowledgement
                        </Button>
                        <Button onClick={() => setReading(undefined)}>
                          Later
                        </Button>
                      </div>
                    ) : (
                      <Button onClick={() => setReading(file_id)}>
                        Acknowledge version {version}
                      </Button>
                    ))}
                  {hr &&
                    status === "approved" &&
                    (report?.file === file_id ? (
                      <div className="policyItem">
                        <h4>Employee acknowledgements · v{version}</h4>
                        <p>
                          Current eligible employees only. Reminders pause
                          during approved leave.
                        </p>
                        {!report.people.length && (
                          <p>No eligible employees on this page.</p>
                        )}
                        <ul className="policyReceipts">
                          {report.people.map((person) => (
                            <li key={person.id}>
                              <strong>
                                {person.name} · {person.number ?? person.id}
                              </strong>
                              <span>
                                {person.acknowledged_at
                                  ? "Acknowledged · " +
                                    new Date(
                                      person.acknowledged_at,
                                    ).toLocaleString()
                                  : person.paused
                                    ? "Reminder paused"
                                    : "Awaiting acknowledgement"}
                              </span>
                            </li>
                          ))}
                        </ul>
                        {report.next && (
                          <Button
                            onClick={() =>
                              request("receipts", {
                                policy_id,
                                version,
                                file_id,
                                after: report.next,
                              })
                            }
                          >
                            Next employees
                          </Button>
                        )}
                        <Button
                          onClick={() =>
                            request("receipts", { policy_id, version, file_id })
                          }
                        >
                          Refresh from first page
                        </Button>
                        <Button onClick={() => setReport(undefined)}>
                          Close report
                        </Button>
                      </div>
                    ) : (
                      <Button
                        onClick={() =>
                          request("receipts", { policy_id, version, file_id })
                        }
                      >
                        View acknowledgements
                      </Button>
                    ))}
                  {canSubmit && index === 0 && (
                    <Button
                      onClick={() => {
                        setRestore(false);
                        setDraft(item);
                        setNotice("");
                      }}
                    >
                      Draft next version
                    </Button>
                  )}
                  {canSubmit &&
                    ["superseded", "expired", "withdrawn"].includes(status) && (
                      <Button
                        onClick={() => {
                          setNotice("");
                          setRestore(true);
                          setDraft(item);
                        }}
                      >
                        Restore version {version}
                      </Button>
                    )}
                  {(queue || (history && owner)) &&
                    (decision?.item.file_id === file_id ? (
                      <div className="policyConfirm">
                        {decision.action === "emergency" ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              const form = new FormData(e.currentTarget);
                              void request("emergency", {
                                policy_id,
                                version,
                                file_id,
                                reason: form.get("reason"),
                                incident: form.get("incident"),
                              });
                            }}
                          >
                            <p>
                              This publishes immediately without security
                              review. Access ends on {item.expires_on} at
                              midnight UTC.
                            </p>
                            <label>
                              Emergency reason
                              <select name="reason" required defaultValue="">
                                <option value="">Choose a reason</option>
                                <option value="safety">
                                  Immediate safety risk
                                </option>
                                <option value="legal">
                                  Urgent legal obligation
                                </option>
                                <option value="outage">Service outage</option>
                              </select>
                            </label>
                            <label>
                              Incident reference
                              <input
                                name="incident"
                                required
                                pattern="[A-Z0-9][A-Z0-9_\-]{2,31}"
                                maxLength={32}
                                title="Use 3 to 32 uppercase letters, digits, underscores or hyphens"
                              />
                            </label>
                            <p>
                              Use a ticket code such as INC-102. Leave out
                              personal details.
                            </p>
                            <Button type="submit" className="solid">
                              Confirm emergency approval
                            </Button>
                          </form>
                        ) : (
                          <>
                            <p>
                              {decision.action === "endorse"
                                ? "The Root Owner will make the final decision."
                                : decision.action === "approve"
                                  ? "This replaces the current version when it takes effect. Expiry will not bring an older version back."
                                  : decision.action === "cancel"
                                    ? "This future version will not start. An active policy keeps its original expiry."
                                    : decision.action === "withdraw"
                                      ? "This version will disappear immediately. Any scheduled replacement will still start on its planned date."
                                      : "The current approved version will stay available."}
                            </p>
                            <Button
                              className="solid"
                              onClick={() =>
                                request(decision.action, {
                                  policy_id,
                                  version,
                                  file_id,
                                })
                              }
                            >
                              Confirm {label(decision.action).toLowerCase()}
                            </Button>
                          </>
                        )}
                        <Button onClick={() => setDecision(undefined)}>
                          Cancel decision
                        </Button>
                      </div>
                    ) : (
                      actions.map((action) => (
                        <Button
                          key={action}
                          onClick={() => {
                            setNotice("");
                            setDecision({ action, item });
                          }}
                        >
                          {label(action)}
                        </Button>
                      ))
                    ))}
                </article>
              );
            })}
          </>
        )}
      </fieldset>
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
