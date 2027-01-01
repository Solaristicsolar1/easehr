import { useEffect, useState } from "react";
import {
  LayoutDashboard,
  Users,
  BriefcaseBusiness,
  UserPlus,
  Clock3,
  CalendarDays,
  BookOpen,
  FolderLock,
  Workflow,
  Settings,
  LockKeyhole,
  ArrowUpRight,
  Building2,
  MapPin,
  Mail,
  ChevronRight,
  Menu,
  ShieldCheck,
} from "lucide-react";
import { Brand, Modal } from "./ui";
import type { Company, OwnerSummary, RecordCheck } from "./company";

const sections = [
  ["Overview", LayoutDashboard],
  ["Employees", Users],
  ["Recruitment", BriefcaseBusiness],
  ["Onboarding", UserPlus],
  ["Attendance", Clock3],
  ["Leave management", CalendarDays],
  ["Company policies", BookOpen],
  ["Documents", FolderLock],
  ["AI Agent Centre", Workflow],
  ["Settings", Settings],
] as const;
type Section = (typeof sections)[number][0];
const restricted: Partial<Record<Section, string>> = {
  Recruitment: "Review vacancies submitted by HR before publication.",
  Attendance: "Set attendance rules, assign sites and manage geofences.",
  "Leave management": "Manage the company leave policy and holidays.",
  "Company policies":
    "Review policy submissions and manage the company library.",
  Documents: "Review access to private employee files.",
  "AI Agent Centre":
    "Review agent activity and follow up on recruitment tasks.",
};
export function useFounderNavigation(
  company: Company | null,
  check: RecordCheck,
  practice: boolean,
  busy: boolean,
) {
  const [active, setActive] = useState<Section>("Overview");
  const [locked, setLocked] = useState<Section | null>(null);
  const [menu, setMenu] = useState(false);
  const id = company?.id;
  useEffect(() => {
    setMenu(false);
    setLocked(null);
    setActive("Overview");
    if (!id) return;
    const track = () => {
      const targets = document.querySelectorAll<HTMLElement>("[data-founder]");
      const focused = document.activeElement;
      if (
        focused instanceof HTMLElement &&
        focused.dataset.founder &&
        focused.getBoundingClientRect().bottom > 0 &&
        focused.getBoundingClientRect().top < window.innerHeight
      )
        return;
      let current: Section = "Overview";
      for (const el of targets)
        if (el.getBoundingClientRect().top <= 110)
          current = el.dataset.founder as Section;
      setActive(current);
    };
    window.addEventListener("scroll", track, { passive: true });
    return () => window.removeEventListener("scroll", track);
  }, [id]);
  function needsKey(name: Section) {
    return !!restricted[name] && check !== "recent";
  }
  function go(name: Section) {
    setMenu(false);
    if (needsKey(name)) {
      if (menu)
        document.querySelector<HTMLButtonElement>(".founderToggle")?.focus();
      setLocked(name);
      return;
    }
    const target = document.querySelector<HTMLElement>(
      '[data-founder="' + name + '"]',
    );
    if (!target) return;
    if (target instanceof HTMLDetailsElement) target.open = true;
    setActive(name);
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "start" });
    if (name === "Overview") window.scrollTo(0, 0);
  }
  const nav = company && (
    <nav
      className="founderNav"
      aria-label="Founder workspace"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setMenu(false);
      }}
    >
      <Brand />
      <button
        type="button"
        className="founderToggle"
        aria-expanded={menu}
        aria-controls="founderLinks"
        onClick={() => setMenu(!menu)}
      >
        <Menu size={18} />
        {active}
      </button>
      <div
        className="founderLinks"
        id="founderLinks"
        data-open={menu}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            setMenu(false);
            document
              .querySelector<HTMLButtonElement>(".founderToggle")
              ?.focus();
          }
        }}
      >
        <div className="founderIdentity">
          <Building2 size={18} />
          <div>
            <b>{company.name}</b>
            <small>{practice ? "Practice · Root Owner" : "Root Owner"}</small>
          </div>
        </div>
        {sections.map(([name, Icon]) => (
          <button
            disabled={busy}
            type="button"
            key={name}
            aria-current={active === name ? "location" : undefined}
            onClick={() => go(name)}
            className={name === "AI Agent Centre" ? "agentNav" : undefined}
          >
            <Icon size={18} aria-hidden />
            {name}
            {needsKey(name) && (
              <LockKeyhole aria-label="Passkey required" size={13} />
            )}
          </button>
        ))}
      </div>
      {locked && (
        <Modal title={locked} close={() => setLocked(null)}>
          <p>{restricted[locked]}</p>
          <p>
            {check === "expired"
              ? "Your five-minute security check expired. Sign in again with your passkey."
              : "Your company needs a stronger sign-in for this task. Register two device-bound passkeys, then sign in with one."}
          </p>
          <a href={practice ? "/" : "/#security"}>
            {practice ? "Switch role" : "Open account security"}{" "}
            <ArrowUpRight size={15} />
          </a>
        </Modal>
      )}
    </nav>
  );
  return { nav, go };
}

export function Snapshot({
  data,
  go,
  refresh,
}: {
  data: OwnerSummary;
  go: (section: Section) => void;
  refresh: () => void;
}) {
  const stats = [
    ["Active people", data.people, Users, "Employees"],
    ["Positions", data.positions, BriefcaseBusiness, "Onboarding"],
    ["Locations", data.locations, MapPin, "Attendance"],
    ["Pending invitations", data.invites, Mail, "Settings"],
    ["Vacancies in review", data.vacancies, UserPlus, "Recruitment"],
  ] as const;
  return (
    <>
      <div className="split">
        <h2>Company snapshot</h2>
        <button className="link" onClick={refresh}>
          Refresh totals
        </button>
      </div>
      <div className="founderStats">
        {stats.map(([label, count, Icon, target]) => (
          <button key={label} onClick={() => go(target)}>
            <Icon aria-hidden size={18} />
            <span>{label}</span>
            <b>{count}</b>
          </button>
        ))}
      </div>
    </>
  );
}

export function FounderShortcuts({ go }: { go: (section: Section) => void }) {
  return (
    <section className="surface founderShortcuts">
      <div className="founderLake" aria-hidden />
      <h2>Quick actions</h2>
      {(
        [
          ["Review vacancies", "Recruitment", BriefcaseBusiness],
          ["Set up positions", "Onboarding", UserPlus],
          ["Check agent activity", "AI Agent Centre", Workflow],
          ["Company settings", "Settings", ShieldCheck],
        ] as const
      ).map(([label, target, Icon]) => (
        <button
          key={target}
          onClick={() => go(target)}
          className={target === "AI Agent Centre" ? "agentNav" : undefined}
        >
          <Icon size={17} />
          {label}
          <ChevronRight size={16} />
        </button>
      ))}
    </section>
  );
}
