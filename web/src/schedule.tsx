import { dutyNames, type DutyBlock } from "./duties";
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
  time_off?: { start: string; end: string; minutes: number }[];
  duties?: DutyBlock[];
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
type Week = { epoch?: string; days: Day[]; holidays?: string[] };
type Preview = {
  rows: { day: string; status: string }[];
  snapshot: string | null;
  fields: object;
};
type Holiday = {
  day: string;
  version: number;
  closed: boolean;
  policy: boolean;
};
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
  const [preview, setPreview] = useState<Preview>();
  const [weeks, setWeeks] = useState(1);
  const [holiday, setHoliday] = useState<Holiday>();
  const [dateToCheck, setDateToCheck] = useState("");
  const current = week?.days.find((row) => row.day === day);
  function reset() {
    setPreview(undefined);
    setWeeks(1);
    setWeek(undefined);
    setDay("");
    setNotice("");
  }
  async function request(
    action:
      | "view"
      | "plan"
      | "clear"
      | "preview"
      | "publish"
      | "calendar"
      | "holiday",
    fields: object = {},
  ) {
    setPreview(undefined);
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "schedules", {
        organisation_id: company.id,
        ...(action === "calendar" || action === "holiday"
          ? {}
          : { member_id: member || undefined, first }),
        action,
        ...(["view", "calendar", "holiday"].includes(action)
          ? {}
          : { day, version: current?.version ?? 0, epoch: week?.epoch }),
        ...fields,
      });
      const data = await response.json();
      if (action === "calendar" || action === "holiday") {
        if (
          data.day !== dateToCheck ||
          typeof data.closed !== "boolean" ||
          typeof data.policy !== "boolean" ||
          !Number.isInteger(data.version)
        )
          throw new Error();
        setHoliday(data);
        if (action === "holiday") {
          reset();
          setNotice(
            "Company calendar updated. Reload the schedule to see changes.",
          );
        }
        return;
      }
      if (action === "preview") {
        if (
          !Array.isArray(data.rows) ||
          data.rows.length !== weeks ||
          !data.rows.every(
            (r: Preview["rows"][number]) =>
              typeof r.day === "string" && typeof r.status === "string",
          ) ||
          (data.snapshot !== null && typeof data.snapshot !== "string")
        )
          throw new Error();
        setPreview({ ...data, fields });
        return;
      }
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
      if (action === "publish")
        setNotice(
          `Published ${data.published} dates. Open a later week to see the other entries.`,
        );
      else if (action !== "view")
        setNotice(action === "clear" ? "Plan cleared." : "Shift plan saved.");
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      if (action === "calendar" || action === "holiday") {
        setHoliday(undefined);
        setNotice(
          "Check HR access and choose a future date. Reload the calendar before trying again.",
        );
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
          <details>
            <summary>Company holidays</summary>
            <p>
              Changes affect everyone in this company. Leave balances stay
              unchanged.
            </p>
            <label>
              Holiday date
              <input
                type="date"
                value={dateToCheck}
                onChange={(e) => {
                  setHoliday(undefined);
                  setDateToCheck(e.target.value);
                  setNotice("");
                }}
              />
            </label>
            <Button
              disabled={!dateToCheck}
              onClick={() => request("calendar", { day: dateToCheck })}
            >
              Check holiday
            </Button>
            {holiday && (
              <>
                <p>
                  {holiday.policy
                    ? "Holiday from the leave policy."
                    : holiday.closed
                      ? "Company holiday."
                      : "No holiday set."}
                </p>
                {(!holiday.policy || holiday.closed) && (
                  <Button
                    onClick={() =>
                      request("holiday", {
                        day: holiday.day,
                        version: holiday.version,
                        closed: !holiday.closed,
                      })
                    }
                  >
                    {holiday.closed
                      ? "Remove scheduling holiday"
                      : "Set company holiday"}{" "}
                    · {holiday.day}
                  </Button>
                )}
              </>
            )}
          </details>
        )}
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
                          setPreview(undefined);
                          setWeeks(1);
                          setDay(day === key ? "" : key);
                          setKind(active ? row.kind : "remote");
                        }}
                      >
                        {day === key ? "Close" : active ? "Edit" : "Plan"}
                      </button>
                    )}
                  </div>
                  {week.holidays?.includes(key) && (
                    <strong>Company holiday · </strong>
                  )}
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
                  {row?.time_off?.map((block) => (
                    <p key={block.start} className="orgNote">
                      Approved time off · {block.start} to {block.end} ·{" "}
                      {block.minutes} min
                    </p>
                  ))}
                  {row?.duties?.map((block) => (
                    <p
                      key={block.start + block.end + block.kind}
                      className="orgNote"
                    >
                      <strong>
                        {block.review ? "Review duty" : "Approved duty"} ·{" "}
                        {dutyNames[block.kind]}
                      </strong>
                      <br />
                      {block.start} to {block.end} ·{" "}
                      {block.arrangement === "remote" ? "Remote" : "Off site"}
                    </p>
                  ))}
                  {row?.review && (
                    <p className="orgNote">
                      HR review needed. Check holidays, leave and permissions
                      before relying on this plan.
                    </p>
                  )}
                  {day === key && hr && (
                    <form
                      onChange={() => {
                        setPreview(undefined);
                        setNotice("");
                      }}
                      onSubmit={(e) => {
                        e.preventDefault();
                        const form = new FormData(e.currentTarget);
                        void request(weeks > 1 ? "preview" : "plan", {
                          ...(weeks > 1 ? { weeks } : {}),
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
                      {!active && (
                        <label>
                          Repeat weekly
                          <select
                            value={weeks}
                            onChange={(e) => setWeeks(Number(e.target.value))}
                          >
                            <option value="1">Once</option>
                            {Array.from({ length: 11 }, (_, i) => (
                              <option key={i} value={i + 2}>
                                {i + 2} weeks including this date
                              </option>
                            ))}
                          </select>
                        </label>
                      )}
                      {weeks > 1 && (
                        <p>
                          Work skips holidays. Existing plans are protected.
                          Check every date before publishing.
                        </p>
                      )}
                      {preview && (
                        <>
                          <ol
                            className="siteResults"
                            aria-label="Schedule preview"
                          >
                            {preview.rows.map((row) => (
                              <li key={row.day}>
                                {row.day} · {row.status}
                              </li>
                            ))}
                          </ol>
                          {preview.snapshot ? (
                            <Button
                              className="solid"
                              onClick={() =>
                                request("publish", {
                                  ...preview.fields,
                                  snapshot: preview.snapshot,
                                })
                              }
                            >
                              Publish{" "}
                              {
                                preview.rows.filter((r) => r.status === "Ready")
                                  .length
                              }{" "}
                              dates
                            </Button>
                          ) : (
                            <p role="status">
                              Nothing saved. Resolve conflicts or choose
                              different dates.
                            </p>
                          )}
                        </>
                      )}
                      <Button type="submit" className={preview ? "" : "solid"}>
                        {weeks > 1 ? "Preview schedule" : "Save shift plan"}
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
