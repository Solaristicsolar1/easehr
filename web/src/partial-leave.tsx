import { useState } from "react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

type Shift = {
  day: string;
  zone: string;
  version: number;
  start: string;
  end: string;
  minutes: number;
  kind: string;
  review: boolean;
};
type Item = {
  ticket: string;
  employee: string;
  member_id: string;
  minutes: number;
  shift_minutes: number;
  start: string;
  end: string;
  zone: string;
  state: string;
};
type Decision = "approve" | "reject" | "withdraw";
const labels = { approve: "Approve", reject: "Reject", withdraw: "Withdraw" };

export function PartialLeave({
  company,
  session,
  year,
  manager,
  version,
  lock,
  refresh,
}: {
  company: string;
  session: string;
  year: number;
  manager: boolean;
  version: number;
  lock: () => void;
  refresh: () => void;
}) {
  const [items, setItems] = useState<Item[]>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [day, setDay] = useState("");
  const [shift, setShift] = useState<Shift>();
  const [confirm, setConfirm] = useState<{
    ticket: string;
    action: Decision;
  }>();
  const overnight = shift && shift.start > shift.end;
  const last = overnight
    ? new Date(Date.parse(day) + 86400000).toISOString().slice(0, 10)
    : day;

  async function run(
    action: "list" | "shift" | "submit" | Decision,
    fields: object = {},
  ) {
    setBusy(true);
    setNotice("");
    setConfirm(undefined);
    try {
      const res =
        action === "shift"
          ? await companyRequest(session, "schedules", {
              organisation_id: company,
              action: "view",
              first: day,
            })
          : await companyRequest(session, "partial-leave", {
              organisation_id: company,
              year,
              action,
              ...fields,
            });
      const data = await res.json();
      if (action === "shift") {
        const row = data.days.find((d: Shift) => d.day === day);
        if (!row || row.review || !["onsite", "remote"].includes(row.kind)) {
          setShift(undefined);
          setNotice("Choose a scheduled workday without a review warning.");
          return;
        }
        setShift(row);
        return;
      }
      if (
        !Array.isArray(data.items) ||
        !data.items.every(
          (r: Item) =>
            typeof r.ticket === "string" &&
            typeof r.start === "string" &&
            typeof r.end === "string" &&
            Number.isInteger(r.minutes) &&
            Number.isInteger(r.shift_minutes),
        )
      )
        throw new Error();
      setItems(data.items);
      setShift(undefined);
      setDay("");
      if (action !== "list") {
        setNotice(
          action === "submit"
            ? "Request sent to your manager."
            : "Partial leave updated.",
        );
        refresh();
      }
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      setShift(undefined);
      setItems(undefined);
      setNotice(
        "Could not confirm this change. Reload and check the shift, policy, remaining days and other requests.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="partialLeave">
      <summary>Partial-day leave</summary>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>
          {manager
            ? "Review time off for direct reports before it starts."
            : "Request part of one scheduled shift. Two hours of an eight-hour shift use 0.25 annual leave day."}
        </p>
        <Button onClick={() => run("list")}>
          {items ? "Reload partial leave" : "View partial leave"}
        </Button>
        {items && (
          <>
            {!manager && (
              <>
                <label>
                  Shift start date
                  <input
                    type="date"
                    min={year + "-01-01"}
                    max={year + "-12-31"}
                    value={day}
                    onChange={(e) => {
                      setShift(undefined);
                      setDay(e.target.value);
                      setNotice("");
                    }}
                  />
                </label>
                <Button
                  disabled={!day || !day.startsWith(year + "-")}
                  onClick={() => run("shift")}
                >
                  Check shift
                </Button>
                {shift && (
                  <form
                    key={shift.day + shift.version}
                    onSubmit={(e) => {
                      e.preventDefault();
                      const form = new FormData(e.currentTarget);
                      void run("submit", {
                        day,
                        shift_version: shift.version,
                        policy_version: version,
                        zone: shift.zone,
                        first: form.get("first") ?? day,
                        last: form.get("last") ?? day,
                        start: form.get("start"),
                        end: form.get("end"),
                      });
                    }}
                  >
                    <p>
                      <strong>
                        {shift.start}–{shift.end}
                        {overnight ? " (+1 day)" : ""}
                      </strong>{" "}
                      · {shift.zone} · {shift.minutes} min
                    </p>
                    {overnight && (
                      <label>
                        Leave start date
                        <input
                          name="first"
                          type="date"
                          min={day}
                          max={last}
                          defaultValue={day}
                          required
                        />
                      </label>
                    )}
                    <label>
                      Time off starts
                      <input name="start" type="time" required />
                    </label>
                    {overnight && (
                      <label>
                        Leave end date
                        <input
                          name="last"
                          type="date"
                          min={day}
                          max={last}
                          defaultValue={last}
                          required
                        />
                      </label>
                    )}
                    <label>
                      Time off ends
                      <input name="end" type="time" required />
                    </label>
                    <Button type="submit" className="solid">
                      Request partial leave
                    </Button>
                  </form>
                )}
              </>
            )}
            {items.length === 0 && <p>No partial requests for {year}.</p>}
            {items.map((row) => (
              <div className="scheduleDay" key={row.ticket}>
                {manager && (
                  <details>
                    <summary>{row.employee}</summary>
                    <code>{row.member_id}</code>
                  </details>
                )}
                <strong>
                  {row.minutes} of {row.shift_minutes} min · {row.state}
                </strong>
                <div>
                  {row.start} to {row.end} ({row.zone})
                </div>
                {row.state === "pending" &&
                  (confirm?.ticket === row.ticket ? (
                    <>
                      <Button
                        className="solid"
                        onClick={() =>
                          run(confirm.action, { ticket: row.ticket })
                        }
                      >
                        Confirm{" "}
                        {confirm.action === "approve"
                          ? "approval"
                          : confirm.action === "reject"
                            ? "rejection"
                            : "withdrawal"}
                      </Button>
                      <Button onClick={() => setConfirm(undefined)}>
                        Go back
                      </Button>
                    </>
                  ) : (
                    (
                      (manager
                        ? ["approve", "reject"]
                        : ["withdraw"]) as Decision[]
                    ).map((action) => (
                      <Button
                        key={action}
                        onClick={() =>
                          setConfirm({ ticket: row.ticket, action })
                        }
                      >
                        {labels[action]} partial leave
                      </Button>
                    ))
                  ))}
              </div>
            ))}
            {items.length === 100 && (
              <small>Showing the first 100 requests, pending first.</small>
            )}
          </>
        )}
      </fieldset>
      {(notice || busy) && (
        <p role="status">{busy ? "Checking time off…" : notice}</p>
      )}
    </details>
  );
}
