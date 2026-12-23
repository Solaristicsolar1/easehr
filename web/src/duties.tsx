import { useState } from "react";
import { BriefcaseBusiness } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company, type Member } from "./company";
import { Button } from "./ui";

export const dutyNames = {
  training: "Training",
  errand: "Company errand",
  business_trip: "Business trip",
  temporary_assignment: "Temporary assignment",
};
const evidence = {
  manager: "Manager confirmation",
  register: "Attendance register",
  certificate: "Certificate",
};
const states = {
  approved: "Approved",
  pending: "Awaiting HR",
  withdrawn: "Withdrawn",
  rejected: "Rejected",
  cancelled: "Cancelled",
};
export type DutyBlock = {
  kind: keyof typeof dutyNames;
  arrangement: "offsite" | "remote";
  start: string;
  end: string;
  review: boolean;
};
type Item = DutyBlock & {
  ticket: string;
  evidence: keyof typeof evidence;
  state: keyof typeof states;
  zone: string;
  source: string;
  mine: boolean;
  started: boolean;
  retrospective: boolean;
};
type Decision = "approve" | "reject" | "withdraw" | "cancel";

export function Duties({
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
  const employee = company.role === "employee";
  const hr = company.role === "hr";
  const [member, setMember] = useState("");
  const [items, setItems] = useState<Item[]>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [confirm, setConfirm] = useState<{
    ticket: string;
    action: Decision;
  }>();
  const [creating, setCreating] = useState(false);
  function reset() {
    setItems(undefined);
    setConfirm(undefined);
    setCreating(false);
    setNotice("");
  }
  async function request(
    action: "list" | "propose" | Decision,
    fields: object = {},
  ) {
    setBusy(true);
    setNotice("");
    setConfirm(undefined);
    try {
      const response = await companyRequest(session, "duties", {
        organisation_id: company.id,
        member_id: member || undefined,
        action,
        ...fields,
      });
      const data = await response.json();
      if (
        !Array.isArray(data.items) ||
        !data.items.every(
          (r: Item) =>
            r &&
            Object.hasOwn(dutyNames, r.kind) &&
            Object.hasOwn(states, r.state) &&
            Object.hasOwn(evidence, r.evidence) &&
            typeof r.ticket === "string" &&
            typeof r.start === "string" &&
            typeof r.end === "string" &&
            typeof r.zone === "string" &&
            typeof r.review === "boolean",
        )
      )
        throw new Error();
      setItems(data.items);
      setCreating(false);
      if (action !== "list")
        setNotice(
          action === "propose"
            ? "Sent for HR review."
            : "Duty updated. Reload any open schedule.",
        );
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      if (e instanceof AccessError && e.status === 400) {
        setNotice(
          "Check dates, time zone and hours. Use up to 31 days and avoid missing or repeated local times.",
        );
        return;
      }
      reset();
      setNotice(
        "Could not confirm this duty. Reload and check access, other duties, approved leave, holidays and rest days.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>Official duties</h2>
        <BriefcaseBusiness size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>
          {hr
            ? "Review requests independently. Check the instructions and dates before approval."
            : employee
              ? "Request confirmation for work away from your usual location."
              : "Propose an assignment for a direct report. HR reviews each request."}
        </p>
        {!employee && (
          <label>
            Duty employee
            <select
              value={member}
              onChange={(e) => {
                reset();
                setMember(e.target.value);
              }}
            >
              <option value="">Choose an employee</option>
              {members
                .filter((m) => !m.role || m.role === "employee")
                .map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} · {m.id}
                  </option>
                ))}
            </select>
          </label>
        )}
        <Button disabled={!employee && !member} onClick={() => request("list")}>
          {items ? "Reload duties" : "View duties"}
        </Button>
        {items && (
          <>
            {!hr && (
              <Button
                className="solid"
                onClick={() => {
                  setCreating(!creating);
                  setConfirm(undefined);
                  setNotice("");
                }}
              >
                {creating ? "Close request" : "New duty request"}
              </Button>
            )}
            {creating && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const values = Object.fromEntries(
                    new FormData(e.currentTarget),
                  );
                  void request("propose", values);
                }}
              >
                <label>
                  Duty type
                  <select name="kind">
                    {Object.entries(dutyNames).map(([key, title]) => (
                      <option key={key} value={key}>
                        {title}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Work location
                  <select name="arrangement">
                    <option value="offsite">Off site</option>
                    <option value="remote">Remote</option>
                  </select>
                </label>
                <p>
                  Up to 31 days. For verbal instructions, the start can be up to
                  seven days ago. Enter the actual end date for overnight work.
                </p>
                <label>
                  Duty start date
                  <input required type="date" name="first" />
                </label>
                <label>
                  Duty start time
                  <input required type="time" name="start" />
                </label>
                <label>
                  Duty end date
                  <input required type="date" name="last" />
                </label>
                <label>
                  Duty end time
                  <input required type="time" name="end" />
                </label>
                <label>
                  Duty time zone
                  <input
                    required
                    name="zone"
                    maxLength={64}
                    defaultValue={
                      Intl.DateTimeFormat().resolvedOptions().timeZone
                    }
                  />
                </label>
                <label>
                  Expected evidence
                  <select name="evidence">
                    {Object.entries(evidence).map(([key, title]) => (
                      <option key={key} value={key}>
                        {title}
                      </option>
                    ))}
                  </select>
                </label>
                <Button className="solid" type="submit">
                  Send for HR review
                </Button>
              </form>
            )}
            {items.length === 0 && <p>No duties for this employee.</p>}
            {items.map((row) => {
              const actions: Decision[] =
                row.state === "pending"
                  ? hr
                    ? row.review
                      ? ["reject"]
                      : ["approve", "reject"]
                    : row.mine
                      ? ["withdraw"]
                      : []
                  : hr && row.state === "approved" && !row.started
                    ? ["cancel"]
                    : [];
              return (
                <div key={row.ticket} className="scheduleDay">
                  <strong>
                    {dutyNames[row.kind]} · {states[row.state]}
                  </strong>
                  <div>
                    {row.start} to {row.end} ({row.zone})
                  </div>
                  <div>
                    {row.source} request ·{" "}
                    {row.arrangement === "remote" ? "Remote" : "Off site"}
                  </div>
                  <div>Expected evidence · {evidence[row.evidence]}</div>
                  {row.retrospective && (
                    <p className="orgNote">
                      Submitted after the start. Verify the original
                      instructions.
                    </p>
                  )}
                  {row.review && (
                    <p className="orgNote">
                      Calendar conflict. Request HR review before relying on
                      this duty.
                    </p>
                  )}
                  {row.state === "approved" && (
                    <p>Attendance remains unverified.</p>
                  )}
                  {confirm?.ticket === row.ticket ? (
                    <>
                      <Button
                        className="solid"
                        onClick={() =>
                          request(confirm.action, { ticket: row.ticket })
                        }
                      >
                        Confirm {confirm.action}
                      </Button>
                      <Button onClick={() => setConfirm(undefined)}>
                        Go back
                      </Button>
                    </>
                  ) : (
                    actions.map((action) => (
                      <Button
                        key={action}
                        onClick={() =>
                          setConfirm({ ticket: row.ticket, action })
                        }
                      >
                        {action[0].toUpperCase() + action.slice(1)} duty
                      </Button>
                    ))
                  )}
                </div>
              );
            })}
          </>
        )}
      </fieldset>
      {(notice || busy) && (
        <p role="status">{busy ? "Checking duties…" : notice}</p>
      )}
    </section>
  );
}
