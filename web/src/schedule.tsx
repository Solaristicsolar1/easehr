import { useState } from "react";
import { CalendarDays } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company, type Member } from "./company";
import { Button } from "./ui";

const labels = {
  onsite: "On site",
  remote: "Remote",
  rest: "Rest day",
  clear: "Unplanned",
};
type Day = {
  day: string;
  version: number;
  kind: keyof typeof labels;
  site: string | null;
  zone: string | null;
  start: string | null;
  end: string | null;
  minutes: number | null;
  review: boolean;
};
type Week = { epoch?: string; days: Day[] };
const format = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

export function Schedule({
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
  const hr = company.role === "hr";
  const [member, setMember] = useState("");
  const [first, setFirst] = useState(() =>
    new Date().toLocaleDateString("sv-SE"),
  );
  const [week, setWeek] = useState<Week>();
  const [day, setDay] = useState("");
  const [kind, setKind] = useState("remote");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const current = week?.days.find((row) => row.day === day);
  function reset() {
    setWeek(undefined);
    setDay("");
    setNotice("");
  }
  async function request(
    action: "view" | "plan" | "clear",
    fields: object = {},
  ) {
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "schedules", {
        organisation_id: company.id,
        member_id: member || undefined,
        action,
        first,
        ...(action === "view"
          ? {}
          : { day, version: current?.version ?? 0, epoch: week?.epoch }),
        ...fields,
      });
      const data = await response.json();
      if (
        !Array.isArray(data.days) ||
        (hr && typeof data.epoch !== "string") ||
        !data.days.every(
          (row: Day) =>
            typeof row.day === "string" &&
            Object.hasOwn(labels, row.kind) &&
            Number.isInteger(row.version) &&
            typeof row.review === "boolean",
        )
      )
        throw new Error();
      setWeek(data);
      setDay("");
      if (action !== "view")
        setNotice(action === "clear" ? "Plan cleared." : "Shift plan saved.");
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      if (e instanceof AccessError && e.status === 400)
        setNotice(
          "Check the date, time zone and hours. Avoid times skipped or repeated when clocks change.",
        );
      else {
        reset();
        setNotice(
          "Could not confirm the schedule. Reload and check access, future dates, site permissions, overlapping shifts and leave.",
        );
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>{hr ? "Work schedules" : "My schedule"}</h2>
        <CalendarDays size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        {hr && (
          <label>
            Employee schedule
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
        <label>
          Seven days starting
          <input
            type="date"
            value={first}
            min="2000-01-01"
            max="9998-12-25"
            onChange={(e) => {
              reset();
              setFirst(e.target.value);
            }}
          />
        </label>
        <Button
          disabled={
            !first ||
            first < "2000-01-01" ||
            first > "9998-12-25" ||
            (hr && !member)
          }
          onClick={() => request("view")}
        >
          {week ? "Reload schedule" : "View schedule"}
        </Button>
        {week && (
          <>
            <p>Shifts appear on their start date in the time zone shown.</p>
            {Array.from({ length: 7 }, (_, i) => {
              const date = new Date(Date.parse(first) + 86400000 * i);
              const key = date.toISOString().slice(0, 10);
              const row = week.days.find((r) => r.day === key);
              const active = row && row.kind !== "clear";
              return (
                <div key={key} className="scheduleDay">
                  <div className="split">
                    <strong>{format.format(date)}</strong>
                    {hr && (
                      <button
                        type="button"
                        className="link"
                        aria-label={"Plan " + key}
                        onClick={() => {
                          setNotice("");
                          setDay(day === key ? "" : key);
                          setKind(active ? row.kind : "remote");
                        }}
                      >
                        {day === key ? "Close" : active ? "Edit" : "Plan"}
                      </button>
                    )}
                  </div>
                  {labels[row?.kind ?? "clear"]}
                  {row?.site && " · " + row.site}
                  {active && (
                    <>
                      {row.kind !== "rest" && row.start && row.end && (
                        <div>
                          {row.start}–{row.end}
                          {row.end < row.start ? " (+1 day)" : ""} ·{" "}
                          {row.minutes} min
                        </div>
                      )}
                      <div>{row.zone}</div>
                    </>
                  )}
                  {row?.review && (
                    <p className="orgNote">
                      HR review needed. Check leave and permissions before
                      relying on this plan.
                    </p>
                  )}
                  {day === key && hr && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const form = new FormData(e.currentTarget);
                        void request("plan", {
                          kind,
                          zone: form.get("zone"),
                          site: form.get("site") ?? undefined,
                          start: form.get("start") ?? undefined,
                          end: form.get("end") ?? undefined,
                        });
                      }}
                    >
                      <label>
                        Day type
                        <select
                          value={kind}
                          onChange={(e) => setKind(e.target.value)}
                        >
                          <option value="remote">Remote</option>
                          <option value="onsite">On site</option>
                          <option value="rest">Rest day</option>
                        </select>
                      </label>
                      {kind === "onsite" && (
                        <label>
                          Shift site code
                          <input
                            name="site"
                            pattern="[A-Z0-9][A-Z0-9_\-]{0,31}"
                            required
                            maxLength={32}
                            defaultValue={row?.site ?? ""}
                            onInput={(e) =>
                              (e.currentTarget.value =
                                e.currentTarget.value.toUpperCase())
                            }
                          />
                        </label>
                      )}
                      <label>
                        Shift time zone
                        <input
                          name="zone"
                          required
                          maxLength={64}
                          defaultValue={
                            row?.zone ??
                            Intl.DateTimeFormat().resolvedOptions().timeZone
                          }
                          placeholder="Africa/Lagos"
                        />
                      </label>
                      {kind === "onsite" && (
                        <p>
                          Use the site’s time zone. Permission must cover the
                          full shift.
                        </p>
                      )}
                      {kind !== "rest" && (
                        <>
                          <label>
                            Start time
                            <input
                              name="start"
                              type="time"
                              required
                              defaultValue={
                                row?.kind === "rest"
                                  ? "09:00"
                                  : (row?.start ?? "09:00")
                              }
                            />
                          </label>
                          <label>
                            End time
                            <input
                              name="end"
                              type="time"
                              required
                              defaultValue={
                                row?.kind === "rest"
                                  ? "17:00"
                                  : (row?.end ?? "17:00")
                              }
                            />
                          </label>
                          <p>An earlier end time means the following day.</p>
                        </>
                      )}
                      <Button type="submit" className="solid">
                        Save shift plan
                      </Button>
                      {active && (
                        <Button onClick={() => request("clear")}>
                          Clear plan for {format.format(date)}
                        </Button>
                      )}
                    </form>
                  )}
                </div>
              );
            })}
          </>
        )}
      </fieldset>
      {(notice || busy) && (
        <p role="status">{busy ? "Checking schedule…" : notice}</p>
      )}
    </section>
  );
}
