import { useState } from "react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";

type Ticket = { id: string; state: string };
type Options = {
  reviewers: { id: string; name: string; role: string }[];
  mine: Ticket[];
};
const states: Record<string, string> = {
  queued: "Waiting for routing",
  held: "Reviewer unavailable. Use another safe channel.",
  review: "Awaiting human review",
  priority: "Urgent · Awaiting human review",
  acknowledged: "Reviewer acknowledged receipt",
};
export function PrivateReports({
  company,
  session,
  lock,
}: {
  company: Company;
  session: string;
  lock: () => void;
}) {
  const [options, setOptions] = useState<Options>();
  const [inbox, setInbox] = useState<Ticket[]>();
  const [report, setReport] = useState<{ id: string; message: string }>();
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const reviewer =
    (company.role === "hr" && company.scope === "directory") ||
    (company.role === "admin" && company.scope === "roles");
  async function request(action: string, data: object = {}) {
    const response = await companyRequest(session, "cases", {
      organisation_id: company.id,
      action,
      ...data,
    });
    return response.json();
  }
  function clear() {
    setOptions(undefined);
    setInbox(undefined);
    setReport(undefined);
    setNotice("");
  }
  async function run(task: () => Promise<void>) {
    setBusy(true);
    setNotice("");
    try {
      await task();
    } catch (error) {
      clear();
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Couldn’t confirm this action. Sign in again and check your receipts before resubmitting. The local server needs a case key.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <h2 id="private-reports" tabIndex={-1}>
        Confidential reports
      </h2>
      <p>
        For immediate danger, contact local emergency services now. This demo
        has no live emergency response.
      </p>
      <fieldset disabled={busy}>
        <div className="inline">
          <Button
            onClick={() =>
              void run(async () => {
                clear();
                setOptions(await request("options"));
              })
            }
          >
            Report or check status
          </Button>
          {reviewer && (
            <Button
              onClick={() =>
                void run(async () => {
                  clear();
                  setInbox((await request("inbox")).cases);
                })
              }
            >
              Reviewer inbox
            </Button>
          )}
          {(options || inbox || notice) && (
            <Button onClick={clear}>Close</Button>
          )}
        </div>
        <p role="status">{busy ? "Checking access…" : notice}</p>
        {options && (
          <>
            {options.mine.length > 0 && (
              <>
                <h3>Recent receipts</h3>
                {options.mine.map((item) => (
                  <p key={item.id}>
                    {states[item.state]}
                    <br />
                    <small>{item.id}</small>
                  </p>
                ))}
              </>
            )}
            {!options.reviewers.length ? (
              <p>
                No eligible reviewer. Contact a trusted independent person
                directly.
              </p>
            ) : (
              <form
                method="post"
                onSubmit={(event) => {
                  event.preventDefault();
                  const values = new FormData(event.currentTarget);
                  void run(async () => {
                    const receipt = await request("submit", {
                      reviewer: values.get("reviewer"),
                      message: values.get("message"),
                      urgent: values.has("urgent"),
                      independent: values.has("independent"),
                    });
                    setOptions(undefined);
                    setNotice(
                      "Report received. Save your reference " +
                        receipt.id +
                        ". Check status here for human acknowledgement.",
                    );
                  });
                }}
              >
                <p>
                  This report is linked to your account. Only your selected
                  reviewer can open the text in EaseHive HR. Use fictional
                  details.
                </p>
                <label>
                  Independent reviewer
                  <select required name="reviewer" defaultValue="">
                    <option disabled value="">
                      Select a safe recipient
                    </option>
                    {options.reviewers.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} · {r.role === "hr" ? "HR" : "Security"} ·{" "}
                        {r.id.slice(0, 8)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  What happened?
                  <textarea
                    name="message"
                    required
                    maxLength={4000}
                    rows={5}
                    autoComplete="off"
                    spellCheck={false}
                  />
                </label>
                <label className="reportCheck">
                  <input type="checkbox" name="urgent" /> Needs urgent review
                </label>
                <label className="reportCheck">
                  <input required type="checkbox" name="independent" /> I
                  confirm this reviewer is independent of the issue.
                </label>
                <Button type="submit" className="solid">
                  Submit confidential report
                </Button>
              </form>
            )}
          </>
        )}
        {inbox && !report && (
          <>
            {!inbox.length && <p>No reports waiting for you.</p>}
            {inbox.map((item) => (
              <Button
                key={item.id}
                onClick={() =>
                  void run(async () =>
                    setReport({
                      id: item.id,
                      message: (await request("read", { id: item.id })).message,
                    }),
                  )
                }
              >
                {states[item.state]} · {item.id.slice(0, 8)}
              </Button>
            ))}
          </>
        )}
        {report && (
          <>
            <p className="reportBody">{report.message}</p>
            <Button
              onClick={() =>
                void run(async () => {
                  await request("ack", { id: report.id });
                  clear();
                  setNotice(
                    "Receipt acknowledged. Follow up privately. This report is now outside the waiting queue.",
                  );
                })
              }
            >
              Acknowledge receipt
            </Button>
          </>
        )}
      </fieldset>
    </section>
  );
}
