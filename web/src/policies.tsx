import { useState } from "react";
import { BookOpen } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";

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
type Version = {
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
type Decision = "approve" | "return" | "withdraw" | "cancel";
const decisions = {
  approve: "Approve for everyone",
  return: "Return to HR",
  withdraw: "Withdraw policy",
  cancel: "Cancel schedule",
};

export function Policies({
  company,
  session,
  lock,
}: {
  company: Company;
  session: string;
  lock: () => void;
}) {
  const [items, setItems] = useState<Version[]>();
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
  async function request(action: string, fields: object = {}) {
    setBusy(true);
    setNotice("");
    setDecision(undefined);
    try {
      const response = await companyRequest(session, "policies", {
        organisation_id: company.id,
        action,
        ...fields,
      });
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error();
      setItems(data.items);
      setHistory(action !== "list");
      setDraft(undefined);
      if (action === "cancel")
        setNotice(
          "Schedule cancelled. Refresh the library to see current policies.",
        );
      if (action === "submit" || action === "restore")
        setNotice("Submitted for owner review.");
      if (action === "approve")
        setNotice(
          data.items[0]?.status === "scheduled"
            ? "Approved for the scheduled start date."
            : "Approved. Everyone in this company can read this version.",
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
          "Could not confirm changes. Check policy access, dates and whether a newer version exists. Sign in again if your passkey session is over five minutes old.",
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
        <h2>Policy library</h2>
        <BookOpen size={20} aria-hidden />
      </div>
      <p>
        {hr
          ? "Submit company-wide policies for the Root Owner to review."
          : owner
            ? "Review HR submissions and manage current policies."
            : "Read the current policies approved for your company."}
      </p>
      <fieldset disabled={busy} aria-busy={busy}>
        {draft !== undefined ? (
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
              void request("submit", {
                ...dates,
                policy_id: draft?.policy_id,
                version: (draft?.version ?? 0) + 1,
                content: { title: form.get("title"), body: form.get("body") },
              });
            }}
          >
            <strong>
              Version {draft && latest ? latest.version + 1 : 1} · Company-wide
            </strong>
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
                {history ? "All policies" : "Refresh policies"}
              </button>
              <button
                className="link"
                type="button"
                onClick={() => {
                  setItems(undefined);
                  setNotice("");
                  setDecision(undefined);
                }}
              >
                Close library
              </button>
            </div>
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
            {items.length === 0 && (
              <p>
                {owner || hr
                  ? "No policies submitted yet."
                  : "No current policies."}
              </p>
            )}
            {items.map((item, index) => {
              const { policy_id, version, file_id, status, content } = item;
              const actions: Decision[] =
                status === "pending"
                  ? ["approve", "return"]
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
                  {history || (!owner && !hr) ? (
                    <p className="reportBody" dir="auto">
                      {content.body}
                    </p>
                  ) : (
                    <Button onClick={() => request("history", { policy_id })}>
                      View versions
                    </Button>
                  )}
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
                  {history &&
                    owner &&
                    (decision?.item.file_id === file_id ? (
                      <div className="policyConfirm">
                        <p>
                          {decision.action === "approve"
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
                          Confirm {decisions[decision.action].toLowerCase()}
                        </Button>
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
                          {decisions[action]}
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
