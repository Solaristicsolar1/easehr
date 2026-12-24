import { useState } from "react";
import { BookOpen } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";

const labels = {
  pending: "Awaiting review",
  approved: "Current",
  returned: "Returned to HR",
  superseded: "Replaced",
  withdrawn: "Withdrawn",
};
type Version = {
  policy_id: string;
  file_id: string;
  version: number;
  status: keyof typeof labels;
  submitted_at: string;
  decided_at: string | null;
  withdrawn_at: string | null;
  content: { title: string; body: string };
};
type Decision = "approve" | "return" | "withdraw";
const decisions = {
  approve: "Approve for everyone",
  return: "Return to HR",
  withdraw: "Withdraw policy",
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
      if (action === "submit") setNotice("Submitted for owner review.");
      if (action === "approve")
        setNotice("Approved. Everyone in this company can read this version.");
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
          "Could not confirm access or changes. Check that policies are enabled, sign in again with your passkey and reload.",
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
              void request("submit", {
                policy_id: draft?.policy_id,
                version: (draft?.version ?? 0) + 1,
                content: { title: form.get("title"), body: form.get("body") },
              });
            }}
          >
            <strong>Version {(draft?.version ?? 0) + 1} · Company-wide</strong>
            <p>
              Practice only. Use fictional text and leave out personal
              information.
            </p>
            <label>
              Policy title
              <input
                required
                maxLength={120}
                name="title"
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
                defaultValue={draft?.content.body}
              />
            </label>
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
                  {history || (!owner && !hr) ? (
                    <p className="reportBody" dir="auto">
                      {content.body}
                    </p>
                  ) : (
                    <Button onClick={() => request("history", { policy_id })}>
                      View versions
                    </Button>
                  )}
                  {history &&
                    hr &&
                    index === 0 &&
                    version < 50 &&
                    status !== "pending" && (
                      <Button
                        onClick={() => {
                          setDraft(item);
                          setNotice("");
                        }}
                      >
                        Draft next version
                      </Button>
                    )}
                  {history &&
                    owner &&
                    (decision?.item.file_id === file_id ? (
                      <div className="policyConfirm">
                        <p>
                          {decision.action === "approve"
                            ? "This replaces any current version for everyone in the company."
                            : decision.action === "withdraw"
                              ? "Employees will lose access. Older versions will stay archived."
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
