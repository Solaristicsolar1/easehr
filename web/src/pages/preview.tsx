import Head from "next/head";
import { useState } from "react";
import {
  LayoutDashboard,
  Users,
  CalendarDays,
  CalendarClock,
  CircleCheck,
  CircleX,
  Clock3,
  ArrowRight,
  Plus,
  ChevronRight,
  Building2,
  TreePalm,
  RotateCcw,
  ChevronLeft,
  PanelLeft,
} from "lucide-react";
import { Brand, ThemeButton, Modal, Button, SearchBox, DataTable } from "../ui";
import {
  people,
  initial,
  validate,
  available,
  dates,
  type Leave,
  type Status,
} from "../demo";

const pages = ["Overview", "Requests", "People"] as const;
const statuses = ["Pending", "Approved", "Declined"] as const;
const icons = { Pending: Clock3, Approved: CircleCheck, Declined: CircleX };
type PageName = (typeof pages)[number];
function Person({ id }: { id: number }) {
  const [name, team] = people[id];
  return (
    <div className="inline">
      <span aria-hidden className={"avatar tone" + (id % 4)}>
        {name
          .split(" ")
          .map((n) => n[0])
          .join("")}
      </span>
      <div>
        <b>{name}</b>
        <small>{team}</small>
      </div>
    </div>
  );
}
function Badge({ status }: { status: Status }) {
  const Icon = icons[status];
  return (
    <span className={"badge " + status}>
      <Icon size={14} />
      {status}
    </span>
  );
}
function Navigation({
  page,
  go,
  pending,
}: {
  page: PageName;
  go: (p: PageName) => void;
  pending: number;
}) {
  return (
    <nav aria-label="Workspace">
      {pages.map((name, i) => {
        const Icon = [LayoutDashboard, CalendarDays, Users][i];
        return (
          <button
            key={name}
            aria-current={name === page ? "page" : undefined}
            onClick={() => go(name)}
          >
            <Icon size={19} />
            {name}
            {i === 1 && <span>{pending}</span>}
          </button>
        );
      })}
    </nav>
  );
}
function Availability({ rows }: { rows: Leave[] }) {
  const [week, setWeek] = useState(0);
  const days = Array.from({ length: 7 }, (_, i) => 15 + i + week * 7);
  const values = days.map((day) => available(rows, day));
  return (
    <div className="surface chart">
      <div className="split">
        <h2>Team availability</h2>
        <div className="inline range">
          <button
            disabled={!week}
            aria-label="Previous week"
            onClick={() => setWeek(0)}
          >
            <ChevronLeft size={16} />
          </button>
          Jun {days[0]}–{days[6]}
          <button
            disabled={!!week}
            aria-label="Next week"
            onClick={() => setWeek(1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div className="key">
        <span />
        Available <span />
        On leave
      </div>
      <svg
        className="bars"
        viewBox="0 0 490 182"
        role="img"
        aria-label={days
          .map(
            (day, i) =>
              "June " +
              day +
              ": " +
              values[i] +
              " of " +
              people.length +
              " available",
          )
          .join(", ")}
      >
        {[0, 3, 6, 9, 12].map((n) => (
          <g key={n}>
            <text x="0" y={149 - n * 11}>
              {n}
            </text>
            <path
              d={"M26 " + (145 - n * 11) + "h460"}
              stroke="var(--line)"
              strokeDasharray="4 4"
            />
          </g>
        ))}
        {values.map((v, i) => (
          <g key={i} transform={"translate(" + (57 + 66 * i) + " 0)"}>
            <title>{v + " of " + people.length + " available"}</title>
            <rect
              x="-17"
              y={145 - people.length * 11}
              width="34"
              height={people.length * 11}
              rx="5"
              fill="var(--pale)"
            />
            <rect
              x="-17"
              y={145 - v * 11}
              width="34"
              height={v * 11}
              rx="5"
              fill="var(--accent)"
            />
            <text
              textAnchor="middle"
              y={145 - v * 11 + 21}
              fill="var(--paper)"
              fontWeight="600"
            >
              {v}
            </text>
            <text textAnchor="middle" y={164}>
              {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i]}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
function NewRequest({
  rows,
  save,
}: {
  rows: Leave[];
  save: (r: Leave) => void;
}) {
  const [error, setError] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        const r: Leave = {
          person: Number(data.get("person")),
          start: Number(data.get("Start")?.toString().slice(-2)),
          end: Number(data.get("End")?.toString().slice(-2)),
          status: "Pending",
        };
        const msg = validate(rows, r);
        if (msg) setError(msg);
        else save(r);
      }}
    >
      <p>Demo only. Choose dates from June 15–30, 2026.</p>
      <label>
        Team member
        <select name="person">
          {people.map(([n], id) => (
            <option key={id} value={id}>
              {n}
            </option>
          ))}
        </select>
      </label>
      {["Start", "End"].map((label) => (
        <label key={label}>
          {label} date
          <input
            name={label}
            type="date"
            required
            min="2026-06-15"
            max="2026-06-30"
          />
        </label>
      ))}
      {error && <p role="alert">{error}</p>}
      <Button type="submit" className="solid">
        Create demo request
      </Button>
    </form>
  );
}
export default function Preview() {
  const [rows, setRows] = useState(initial);
  const [page, setPage] = useState<PageName>("Overview");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Leave | "new" | "reset" | null>(
    null,
  );
  const [collapsed, setCollapsed] = useState(false);
  const [notice, setNotice] = useState("");
  const pending = rows.filter((r) => r.status === "Pending").length;
  const upcoming = rows
    .filter((r) => r.status === "Approved" && r.start > 15)
    .sort((a, b) => a.start - b.start);
  const match = (id: number) =>
    people[id].join(" ").toLowerCase().includes(query.trim().toLowerCase());
  const filtered = rows.filter(
    (r) =>
      match(r.person) &&
      (!filter ||
        (filter === "Today"
          ? r.status === "Approved" && r.start === 15
          : filter === r.status)),
  );
  function go(target: PageName, status = "") {
    setFilter(status);
    setPage(target);
    setQuery("");
    setNotice("");
  }
  function finish(list: Leave[], msg: string) {
    setRows(list);
    setSelected(null);
    go("Requests");
    setNotice(msg);
  }
  const overview = page === "Overview";
  return (
    <>
      <Head>
        <title>{page + " · EaseHive HR demo"}</title>
        <link rel="icon" href="/icon.svg" />
      </Head>
      <main className={"desk" + (collapsed ? " compact" : "")}>
        <aside className="rail">
          <button
            className="homeBrand"
            aria-label="EaseHive HR overview"
            onClick={() => go("Overview")}
          >
            <Brand />
          </button>
          <div className="company inline">
            <Building2 size={21} />
            <div>
              <b>Acacia Studio</b>
              <small>HR workspace</small>
            </div>
          </div>
          <Navigation {...{ page, go, pending }} />
          <div className="art" />
          <div className="profile inline">
            <span className="avatar">AO</span>
            <div>
              <b>Amara Obi</b>
              <small>HR manager</small>
            </div>
          </div>
        </aside>
        <div className="workspace">
          <div className="toolbar split">
            <div className="inline">
              <button
                className="collapse"
                aria-label="Toggle sidebar"
                aria-expanded={!collapsed}
                onClick={() => setCollapsed(!collapsed)}
              >
                <PanelLeft size={19} />
              </button>
              <span className="crumb">Workspace</span>
              <span className="mobileName">Acacia Studio</span>
              <ChevronRight size={15} />
              <b>{page}</b>
            </div>
            <div className="inline">
              <span className="demo">Demo data</span>
              <button
                aria-label="Reset demo"
                title="Reset demo"
                onClick={() => setSelected("reset")}
              >
                <RotateCcw size={17} />
              </button>
              <ThemeButton />
            </div>
          </div>
          <div className="board">
            <div className="split heading">
              <div>
                <h1>
                  {overview
                    ? "Good morning, Amara"
                    : page === "Requests"
                      ? "Time off requests"
                      : "People"}
                </h1>
                <div className="inline sub">
                  <CalendarDays size={16} />
                  Monday, June 15, 2026
                </div>
              </div>
              <Button className="solid" onClick={() => setSelected("new")}>
                <Plus size={18} />
                New request
              </Button>
            </div>
            {notice && (
              <div role="status" className="notice">
                {notice}
              </div>
            )}
            {overview && (
              <>
                <div className="metrics surface">
                  {[
                    "Team members",
                    "On leave today",
                    "Pending review",
                    "Approved",
                  ].map((label, i) => {
                    const Icon = [Users, TreePalm, CalendarClock, CircleCheck][
                      i
                    ];
                    const count = [
                      people.length,
                      people.length - available(rows, 15),
                      pending,
                      rows.filter((r) => r.status === "Approved").length,
                    ][i];
                    return (
                      <button
                        key={label}
                        onClick={() =>
                          go(
                            i ? "Requests" : "People",
                            ["", "Today", "Pending", "Approved"][i],
                          )
                        }
                      >
                        <span className={"tile tone" + i}>
                          <Icon size={21} />
                        </span>
                        <span>
                          {label}
                          <strong>{count}</strong>
                        </span>
                      </button>
                    );
                  })}
                </div>
                <div className="panels">
                  <Availability rows={rows} />
                  <div className="surface upcoming">
                    <div className="split">
                      <h2>Upcoming leave</h2>
                      <button
                        className="link"
                        onClick={() => go("Requests", "Approved")}
                      >
                        View all <ArrowRight size={15} />
                      </button>
                    </div>
                    {upcoming.slice(0, 3).map((r) => (
                      <button
                        key={r.person + "-" + r.start}
                        className="split event"
                        onClick={() => setSelected(r)}
                      >
                        <Person id={r.person} />
                        <span>{dates(r)}</span>
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}
            <div className="surface records">
              <div className="split controls">
                <h2>
                  {overview
                    ? "Recent requests"
                    : page === "People"
                      ? "Team directory"
                      : "All requests"}
                </h2>
                {overview ? (
                  <button className="link" onClick={() => go("Requests")}>
                    View all <ArrowRight size={15} />
                  </button>
                ) : (
                  <div className="inline">
                    <SearchBox value={query} onChange={setQuery} />
                    {page === "Requests" && (
                      <select
                        aria-label="Filter requests"
                        value={filter}
                        onChange={(e) => setFilter(e.target.value)}
                      >
                        <option value="">All statuses</option>
                        {statuses.map((s) => (
                          <option key={s}>{s}</option>
                        ))}
                        <option value="Today">On leave today</option>
                      </select>
                    )}
                  </div>
                )}
              </div>
              {page === "People" ? (
                <DataTable
                  caption="Team directory"
                  columns={["Team member", "Today", "Requests"]}
                >
                  {people.map(
                    (_, id) =>
                      match(id) && (
                        <tr key={id}>
                          <td>
                            <Person id={id} />
                          </td>
                          <td>
                            {rows.some(
                              (r) =>
                                r.person === id &&
                                r.status === "Approved" &&
                                r.start === 15,
                            )
                              ? "On leave"
                              : "Available"}
                          </td>
                          <td>
                            <button
                              className="link"
                              onClick={() => {
                                go("Requests");
                                setQuery(people[id][0]);
                              }}
                            >
                              View requests <ArrowRight size={15} />
                            </button>
                          </td>
                        </tr>
                      ),
                  )}
                </DataTable>
              ) : (
                <DataTable
                  caption="Time off"
                  columns={[
                    "Team member",
                    "Dates",
                    "Calendar days",
                    "Status",
                    "Details",
                  ]}
                >
                  {filtered.slice(0, overview ? 4 : undefined).map((r) => (
                    <tr key={rows.indexOf(r)}>
                      <td>
                        <Person id={r.person} />
                      </td>
                      <td>{dates(r)}</td>
                      <td>
                        {r.end - r.start + 1}
                        <span className="units">
                          {r.start === r.end ? " day" : " days"}
                        </span>
                      </td>
                      <td>
                        <Badge status={r.status} />
                      </td>
                      <td>
                        <button
                          className="link"
                          aria-label={
                            "Open " + people[r.person][0] + " " + dates(r)
                          }
                          onClick={() => setSelected(r)}
                        >
                          {r.status === "Pending" ? "Review" : "View"}
                          <ChevronRight size={15} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </DataTable>
              )}
              {(page === "People"
                ? !people.some((_, id) => match(id))
                : !filtered.length) && (
                <div className="empty" role="status">
                  No matches.{" "}
                  <button className="link" onClick={() => go(page)}>
                    Clear filters
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
        {selected && (
          <Modal
            title={
              selected === "new"
                ? "New time off request"
                : selected === "reset"
                  ? "Reset demo data?"
                  : "Request details"
            }
            close={() => setSelected(null)}
          >
            {selected === "new" ? (
              <NewRequest
                rows={rows}
                save={(r) => finish([r, ...rows], "Demo request created.")}
              />
            ) : selected === "reset" ? (
              <>
                <p>This clears changes made in this tab.</p>
                <Button
                  className="solid"
                  onClick={() => {
                    setRows(initial);
                    setSelected(null);
                    go("Overview");
                  }}
                >
                  Reset changes
                </Button>
              </>
            ) : (
              <>
                <Person id={selected.person} />
                <p>{dates(selected)}, 2026</p>
                <Badge status={selected.status} />
                <p>Demo only. Changes disappear on reload.</p>
                {selected.status === "Pending" && (
                  <div className="inline">
                    {(["Declined", "Approved"] as const).map((status) => (
                      <Button
                        key={status}
                        className={status === "Approved" ? "solid" : ""}
                        onClick={() =>
                          finish(
                            rows.map((r) =>
                              r === selected ? { ...r, status } : r,
                            ),
                            "Demo request " + status.toLowerCase() + ".",
                          )
                        }
                      >
                        {status === "Approved" ? "Approve" : "Decline"}
                      </Button>
                    ))}
                  </div>
                )}
              </>
            )}
          </Modal>
        )}
      </main>
    </>
  );
}
