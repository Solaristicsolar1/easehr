import { useState } from "react";
import { CalendarDays } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

const labels = {
  onsite: "On site",
  remote: "Remote",
  duty: "Official duty",
  leave: "On leave",
  rest: "Rest",
};
type Block = {
  day: string;
  start: string;
  end: string;
  kind: keyof typeof labels;
  review: boolean;
};
type Page = { people: { name: string; items: Block[] }[]; next: string | null };

function valid(page: Page) {
  return (
    (page.next === null || typeof page.next === "string") &&
    Array.isArray(page.people) &&
    page.people.every(
      (p) =>
        typeof p.name === "string" &&
        Array.isArray(p.items) &&
        p.items.every(
          (b) =>
            Object.hasOwn(labels, b.kind) &&
            typeof b.review === "boolean" &&
            [b.day, b.start, b.end].every((v) => typeof v === "string"),
        ),
    )
  );
}

export function TeamCalendar({
  company,
  session,
  lock,
}: {
  company: string;
  session: string;
  lock: () => void;
}) {
  const [first, setFirst] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );
  const [selected, select] = useState(0);
  const [page, setPage] = useState<Page>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function load(after: string | null = null) {
    setBusy(true);
    setPage(undefined);
    setNotice("");
    try {
      const response = await companyRequest(session, "team-calendar", {
        organisation_id: company,
        action: "view",
        first,
        after,
      });
      const result: Page = await response.json();
      if (!valid(result)) throw new AccessError(503);
      setPage(result);
    } catch (error) {
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Calendar unavailable. Check your team access and sign in again.",
        );
    } finally {
      setBusy(false);
    }
  }
  const days = page
    ? Array.from({ length: 7 }, (_, i) => {
        const date = new Date(first + "T00:00:00Z");
        date.setUTCDate(date.getUTCDate() + i);
        const day = date.toISOString().slice(0, 10);
        const review = page.people.some((p) =>
          p.items.some((b) => b.day === day && b.review),
        );
        return { day, date, review };
      })
    : [];
  return (
    <section className="surface orgPanel" aria-label="Team calendar">
      <div className="split">
        <h2>Team calendar</h2>
        <CalendarDays size={20} aria-hidden />
      </div>
      <p>
        Seven days of plans for your direct reports. Times are in UTC. Only
        shared sites appear. A blank day does not mean someone is free.
      </p>
      <fieldset disabled={busy} aria-busy={busy}>
        <label>
          Week starting (UTC)
          <input
            type="date"
            min="2000-01-01"
            max="9998-12-31"
            value={first}
            onChange={(e) => {
              setFirst(e.target.value);
              setPage(undefined);
              select(0);
              setNotice("");
            }}
          />
        </label>
        <Button
          disabled={!first || first < "2000-01-01" || first > "9998-12-31"}
          onClick={() => load()}
        >
          {busy
            ? "Loading week…"
            : page
              ? "Refresh from first page"
              : "View week"}
        </Button>
        {notice && <p role="alert">{notice}</p>}
        {page &&
          (!page.people.length ? (
            <p role="status">No direct reports to show.</p>
          ) : (
            <>
              <div className="calendarDays">
                {days.map(({ day, date, review }, i) => (
                  <button
                    type="button"
                    key={day}
                    aria-pressed={selected === i}
                    aria-label={day + (review ? ", needs review" : "")}
                    onClick={() => select(i)}
                  >
                    {date.toLocaleDateString("en-GB", {
                      weekday: "short",
                      timeZone: "UTC",
                    })}
                    <strong>
                      {date.getUTCDate()}
                      {review ? "!" : ""}
                    </strong>
                  </button>
                ))}
              </div>
              <h3 aria-live="polite">
                {days[selected].date.toLocaleDateString("en-GB", {
                  dateStyle: "full",
                  timeZone: "UTC",
                })}
              </h3>
              {days.some((d) => d.review) && (
                <p className="orgNote">
                  Days marked ! have overlapping plans or holiday work. Check
                  with HR before changing a shift.
                </p>
              )}
              {page.people.map(({ name, items }, i) => {
                const blocks = items.filter(
                  (b) => b.day === days[selected].day,
                );
                return (
                  <div key={i} className="scheduleDay">
                    <strong>{name}</strong>
                    {!blocks.length && <div>No visible plan</div>}
                    {blocks.map((b) => (
                      <div className="calendarBlock" key={b.start}>
                        <span>
                          {b.start}–{b.end}
                        </span>
                        <span>{labels[b.kind]}</span>
                        {b.review && (
                          <strong className="leaveState" data-state="pending">
                            Review
                          </strong>
                        )}
                      </div>
                    ))}
                  </div>
                );
              })}
              {page.next && (
                <Button onClick={() => load(page.next)}>Next reports</Button>
              )}
            </>
          ))}
      </fieldset>
    </section>
  );
}
