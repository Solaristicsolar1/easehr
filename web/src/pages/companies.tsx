import { OnboardingAgent } from "../onboarding-agent";
import { Permissions } from "../permissions";
import { FounderShortcuts, Snapshot, useFounderNavigation } from "../founder";
import Head from "next/head";
import { useEffect, useState, useRef, type ReactNode } from "react";
import {
  ChevronDown,
  ArrowLeft,
  ArrowRight,
  Building2,
  ChevronRight,
  MailPlus,
  UserCircle,
  Users,
} from "lucide-react";
import { post, AccessError } from "../account";
import {
  companyPost,
  CompanyAccessError,
  type RecordCheck,
  type OwnerSummary,
  type Company,
  type AgreementHistory,
  type DocumentList,
  type Member,
  type Invitation,
  type Management,
  type Preview,
  type Position,
} from "../company";
import { Brand, ThemeButton, Button } from "../ui";
import { WorkerDocuments } from "../worker-documents";
import { CompanyOverview } from "../company-dashboard";

type Screen =
  | { kind: "verify"; personal?: boolean }
  | { kind: "picker" | "register" | "join" | "blocked" }
  | { kind: "accept"; code: string; details: Preview }
  | {
      kind: "agreements";
      company: Company;
      member: Member;
      history: AgreementHistory;
      older: boolean;
    }
  | { kind: "documents"; company: Company; member: Member; data: DocumentList }
  | {
      kind: "directory";
      company: Company;
      members: Member[];
      owner: OwnerSummary | null;
      recordCheck: RecordCheck;
    }
  | {
      kind: "manage";
      company: Company;
      data: Management;
      managers: Member[];
      review?: Invitation;
      archive?: Position;
    };
const titles = {
  picker: "Your companies",
  register: "Register a company",
  verify: "Confirm your company",
  join: "Join a company",
  accept: "Review invitation",
  directory: "Overview",
  agreements: "Agreement history",
  documents: "Private documents",
  manage: "Positions and invitations",
  blocked: "Check your session",
};
const roleNames: Record<string, string> = {
  root_owner: "Root Owner",
  admin: "Administrator",
  employee: "Employee",
  security: "Security reviewer",
  manager: "Manager",
  hr: "HR",
};
function role(s: string) {
  return roleNames[s] ?? s;
}
function Submit({
  label,
  children,
  save,
}: {
  label: string;
  children: ReactNode;
  save: (fields: FormData) => void;
}) {
  return (
    <form
      method="post"
      onSubmit={(e) => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        e.currentTarget.reset();
        save(fields);
      }}
    >
      {children}
      <Button type="submit" className="solid">
        {label}
        <ArrowRight size={17} />
      </Button>
    </form>
  );
}
function Code({ label }: { label: string }) {
  return (
    <label>
      {label}
      <input
        name="code"
        type="password"
        autoComplete="off"
        required
        minLength={64}
        maxLength={64}
      />
    </label>
  );
}
function text(data: FormData, key: string) {
  return String(data.get(key) || "").trim();
}
function Avatar({ name }: { name: string }) {
  return (
    <span aria-hidden className="orgMark">
      {name
        .split(/\s+/)
        .slice(0, 2)
        .map((v) => v[0])
        .join("")
        .toUpperCase()}
    </span>
  );
}
function Entry({
  name,
  detail,
  choose,
}: {
  name: string;
  detail: string;
  choose?: () => void;
}) {
  const content = (
    <>
      <Avatar name={name} />
      <span>
        <b>{name}</b>
        <small>{detail}</small>
      </span>
      {choose && <ChevronRight size={18} />}
    </>
  );
  return choose ? (
    <button className="orgEntry" onClick={choose}>
      {content}
    </button>
  ) : (
    <div className="orgEntry">{content}</div>
  );
}
export default function Companies() {
  const [view, setView] = useState<Screen>({ kind: "picker" });
  const [companies, setCompanies] = useState<Company[]>([]);
  const [practice, setPractice] = useState(false);
  const [invited, setInvited] = useState(false);
  const [personalEmail, setPersonalEmail] = useState(false);
  const [alreadyFounded, setAlreadyFounded] = useState(false);
  const [canRegister, setCanRegister] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const session = useRef("");
  const heading = useRef<HTMLHeadingElement>(null);
  const { kind } = view;
  function open(next: Screen, success = "") {
    setError("");
    setNotice(success);
    setView(next);
    requestAnimationFrame(() => {
      heading.current?.focus();
      window.scrollTo(0, 0);
    });
  }
  function lock() {
    session.current = "";
    setInvited(false);
    setPersonalEmail(false);
    setCanRegister(false);
    setCompanies([]);
    open({ kind: "blocked" });
  }
  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e) {
      const status = e instanceof AccessError ? e.status : 0;
      if (status === 401) {
        lock();
        return;
      }
      if (
        status === 403 &&
        e instanceof CompanyAccessError &&
        [
          "list",
          "directory",
          "add-position",
          "agreement-history",
          "document-list",
          "manage",
        ].includes(e.action)
      ) {
        setCompanies([]);
        open({ kind: "picker" });
        if (e.action === "list") {
          setCanRegister(false);
          setInvited(false);
          setError(
            "We couldn’t load your company memberships. Refresh this page. If it happens again, sign out and sign back in.",
          );
        } else if (e.action === "directory" || e.action === "add-position") {
          setError(
            "We couldn’t open that company. Refresh to check which companies you can access.",
          );
        } else {
          setError(
            "We couldn’t open " +
              (e.action === "manage"
                ? "invitation management"
                : e.action === "document-list"
                  ? "private documents"
                  : "agreement history") +
              ". Check your role and sign in again with your authenticator within five minutes.",
          );
        }
        return;
      }
      if (
        status === 403 &&
        (kind === "manage" ||
          kind === "directory" ||
          kind === "agreements" ||
          kind === "documents" ||
          kind === "accept")
      ) {
        setCompanies([]);
        open({ kind: "picker" });
      }
      setError(
        status === 429
          ? "Too many attempts. Wait before trying again."
          : status === 403
            ? "Access denied. Check your role or code, then sign out and sign in again for a fresh check."
            : status === 400
              ? "Check the names, email and IDs before trying again."
              : "We couldn’t confirm the result. Reload and check before repeating any action.",
      );
    } finally {
      setBusy(false);
    }
  }
  async function picker(note = "", landing = false, destination?: string) {
    const result = await companyPost(session.current, "list");
    setCompanies(result.companies);
    setInvited(
      result.invited && !result.companies.length && !result.already_founded,
    );
    setPersonalEmail(result.personal_email);
    setAlreadyFounded(result.already_founded);
    setCanRegister(result.can_register);
    const joined = result.companies.find((c) => c.id === destination);
    if (joined) {
      open({ kind: "picker" }, note);
      await directory(joined, note);
      return;
    }
    if (result.companies.length === 1) {
      await directory(result.companies[0]);
      return;
    }
    if (landing && !result.companies.length && !result.already_founded) {
      if (location.hash === "#register") return open({ kind: "register" });
      if (location.hash === "#join") return open({ kind: "join" });
    }
    open({ kind: "picker" }, note);
  }
  useEffect(() => {
    setPractice(location.host === "localhost:8766");
    void run(async () => {
      const current = (await post("sessions")).sessions.find((s) => s.current);
      if (!current?.id) throw new AccessError(401);
      session.current = current.id;
      await picker("", true);
    });
    function restore(e: PageTransitionEvent) {
      if (e.persisted) location.reload();
    }
    window.addEventListener("pagehide", lock);
    window.addEventListener("pageshow", restore);
    return () => {
      window.removeEventListener("pagehide", lock);
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  useEffect(() => {
    if (busy || kind === "blocked") return;
    const timer = setTimeout(lock, 15 * 60 * 1000);
    return () => clearTimeout(timer);
  }, [busy, kind]);
  async function agreements(company: Company, member: Member, before?: number) {
    const history = await companyPost(session.current, "agreement-history", {
      operation: {
        organisation_id: company.id,
        member_id: member.id,
        action: "history",
        before_version: before,
      },
    });
    open({
      kind: "agreements",
      company,
      member,
      history,
      older: before !== undefined,
    });
  }
  async function documents(company: Company, member: Member, note = "") {
    const data = await companyPost(session.current, "document-list", {
      organisation_id: company.id,
      member_id: member.id,
    });
    open({ kind: "documents", company, member, data }, note);
  }
  async function directory(company: Company, note = "") {
    const result = await companyPost(session.current, "directory", {
      organisation_id: company.id,
    });
    open(
      {
        kind: "directory",
        company,
        members: result.members,
        owner: result.owner,
        recordCheck: result.record_check,
      },
      note,
    );
  }
  async function manage(company: Company, msg = "") {
    const data = await companyPost(session.current, "manage", {
      organisation_id: company.id,
    });
    const managers =
      view.kind === "directory"
        ? view.members.filter((member) => member.role === "manager")
        : view.kind === "manage"
          ? view.managers
          : [];
    open({ kind: "manage", company, data, managers }, msg);
  }
  async function mutate(
    company: Company,
    action: "position" | "archive" | "invite" | "approve" | "cancel",
    fields: object,
    msg: string,
  ) {
    await companyPost(session.current, action, {
      ...fields,
      organisation_id: company.id,
    });
    await manage(company, msg);
  }
  const founder = view.kind === "directory" && view.owner ? view.company : null;
  const { nav, go, active } = useFounderNavigation(
    founder,
    view.kind === "directory" ? view.recordCheck : "expired",
    practice,
    busy,
  );
  const welcome =
    kind === "picker" &&
    !companies.length &&
    !busy &&
    !error &&
    !!session.current;
  const title =
    "company" in view
      ? founder && active !== "Overview"
        ? active
        : view.company.name
      : welcome
        ? "Welcome to EaseHive HR"
        : busy && kind === "picker"
          ? "Opening your workspace…"
          : titles[kind];
  return (
    <>
      <Head>
        <title>{title + " · EaseHive HR"}</title>
        <link rel="icon" href="/icon.svg" />
      </Head>
      <main
        className={
          founder ? "desk organisations founderDesk" : "desk organisations"
        }
      >
        {nav}
        <div className="toolbar split">
          {kind === "directory" && companies.length > 1 ? (
            <button
              className="switchCompany"
              disabled={busy}
              onClick={() => void run(() => picker())}
            >
              <ArrowLeft size={16} />
              All companies
            </button>
          ) : founder ? (
            <strong>{founder.name}</strong>
          ) : (
            <button
              className="homeBrand"
              disabled={busy}
              aria-label="EaseHive HR overview"
              onClick={() => {
                history.replaceState(history.state, "", "/companies#overview");
                void run(() => picker());
              }}
            >
              <Brand />
            </button>
          )}
          <div className="inline">
            <a href={practice ? "/" : "/#security"}>
              <UserCircle size={18} />
              {practice ? "Switch role" : "Account security"}
            </a>
            {!practice && session.current && (
              <button
                className="link signOut"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const result = await post("logout");
                    if (!result.signed_out) throw new AccessError(503);
                    lock();
                    location.replace("/");
                  })
                }
              >
                Sign out
              </button>
            )}
            <ThemeButton />
          </div>
        </div>
        <div className="orgBody">
          <fieldset disabled={busy}>
            {!founder &&
              kind !== "directory" &&
              kind !== "agreements" &&
              kind !== "picker" &&
              kind !== "blocked" && (
                <button
                  className="link"
                  onClick={() => void run(() => picker())}
                >
                  <ArrowLeft size={16} />
                  {companies.length === 1 ? "Company overview" : "Back"}
                </button>
              )}
            <div
              className="orgHeading"
              data-founder={
                founder && active === "Overview" ? active : undefined
              }
              tabIndex={-1}
            >
              <h1 ref={heading} tabIndex={-1}>
                {title}
              </h1>
              {"company" in view && (
                <p>
                  {role(view.company.role)} · {founder ? active : titles[kind]}
                </p>
              )}
              {kind === "picker" && !busy && (
                <p>
                  {welcome
                    ? "Let’s get your workspace ready."
                    : "Select a company to see the people you can access."}
                </p>
              )}
            </div>
            {invited &&
              !busy &&
              (kind === "picker" || kind === "directory") && (
                <div className="orgNote">
                  <p role="status">
                    You have a pending invitation. Check your email for the
                    code.
                  </p>
                  <button
                    className="link"
                    onClick={() => open({ kind: "join" })}
                  >
                    Review invitation <ArrowRight size={16} />
                  </button>
                </div>
              )}
            {busy && <p role="status">Checking access…</p>}
            {notice && (
              <p role="status" className="orgNote">
                {notice}
              </p>
            )}
            {error && <p role="alert">{error}</p>}
            {kind === "picker" && !busy && !session.current && (
              <a href="/#security">Return to your account</a>
            )}
            {kind === "blocked" && (
              <p>
                Your session ended or changed.{" "}
                <a href="/#security">Return to your account</a> to continue.
              </p>
            )}
            {welcome && alreadyFounded && (
              <p>
                Contact your company administrator to check your membership.
              </p>
            )}
            {welcome && !alreadyFounded && (
              <div className="surface welcomePanel">
                <div className="panorama" aria-hidden="true" />
                <div className="welcomeChoices">
                  {!alreadyFounded && (
                    <button onClick={() => open({ kind: "register" })}>
                      <Building2 size={24} />
                      <span>
                        <strong>Register a company</strong>Set up your
                        organisation as its owner.
                      </span>
                      <ArrowRight size={18} />
                    </button>
                  )}
                  <button onClick={() => open({ kind: "join" })}>
                    <MailPlus size={24} />
                    <span>
                      <strong>Join a company</strong>Use the invitation code
                      from your employer.
                    </span>
                    <ArrowRight size={18} />
                  </button>
                </div>
              </div>
            )}
            {kind === "picker" && !welcome && !busy && session.current && (
              <div className="orgGrid">
                <div className="surface orgPanel">
                  <div className="split">
                    <h2>Company memberships</h2>
                    <Users size={20} />
                  </div>
                  {companies.map((c) => (
                    <Entry
                      key={c.id}
                      name={c.name}
                      detail={role(c.role) + " · " + c.id.slice(0, 8)}
                      choose={() => void run(() => directory(c))}
                    />
                  ))}
                  {!companies.length && (
                    <p>
                      {error
                        ? "Refresh to check access again."
                        : "No active memberships yet. Join with an invitation or register your company."}
                    </p>
                  )}
                  {error && (
                    <button className="link" onClick={() => location.reload()}>
                      Refresh
                    </button>
                  )}
                </div>
              </div>
            )}
            {kind === "register" && (
              <div className="surface orgPanel narrow">
                {alreadyFounded ? (
                  <p>
                    This account has already registered or owns a company. Each
                    account can register one company.
                  </p>
                ) : (
                  !canRegister && (
                    <div className="orgNote">
                      <h2>Sign in again to register</h2>
                      <p>
                        For security, registration needs a sign-in from the last
                        five minutes. Open account security, sign out and sign
                        in again.
                      </p>
                      <a href="/#security">Open account security</a>
                    </div>
                  )
                )}
                {canRegister && (
                  <>
                    <p>
                      {personalEmail &&
                        "We’ll send a code to the email you signed in with. "}
                      Finish within five minutes of signing in.
                    </p>
                    <Submit
                      label="Send company code"
                      save={(f) =>
                        void run(async () => {
                          const personal =
                            personalEmail || f.get("delivery") === "personal";
                          await companyPost(session.current, "register", {
                            name: text(f, "name"),
                            display_name: text(f, "owner"),
                            personal,
                          });
                          open({ kind: "verify", personal });
                        })
                      }
                    >
                      <label>
                        Company name
                        <input name="name" required maxLength={100} />
                      </label>
                      <label>
                        Your display name
                        <input name="owner" required maxLength={100} />
                      </label>
                      {!personalEmail && (
                        <fieldset className="registrationChoice">
                          <legend>Where should we send the code?</legend>
                          <label>
                            <input
                              type="radio"
                              name="delivery"
                              value="personal"
                              required
                            />
                            <span>
                              Use my personal email
                              <small>
                                Send it to the address I signed in with. Only my
                                email will be verified.
                              </small>
                            </span>
                          </label>
                          <label>
                            <input
                              type="radio"
                              name="delivery"
                              value="company"
                              defaultChecked
                            />
                            <span>
                              Use my company email
                              <small>
                                Send it to my company’s email administrator
                                (postmaster) to verify the company domain.
                              </small>
                            </span>
                          </label>
                        </fieldset>
                      )}
                    </Submit>
                    <button
                      className="link"
                      onClick={() => open({ kind: "verify" })}
                    >
                      I already have a company code
                    </button>
                  </>
                )}
              </div>
            )}
            {kind === "verify" && (
              <div className="surface orgPanel narrow">
                <p>
                  {view.personal === true || personalEmail
                    ? "Check your inbox for the company code."
                    : view.personal === false
                      ? "Ask your company’s email administrator for the code sent to the postmaster."
                      : "Enter the company code you received."}{" "}
                  Check your inbox. The code expires in 30 minutes. Verification
                  makes you the owner and signs out your other browsers.
                </p>
                <Submit
                  label="Verify and create company"
                  save={(f) =>
                    void run(async () => {
                      const r = await companyPost(session.current, "verify", {
                        code: text(f, "code"),
                      });
                      await picker(
                        "Company created. Your employee number is " +
                          r.employee_number +
                          ".",
                        false,
                        r.organisation_id,
                      );
                    })
                  }
                >
                  <Code label="Company code" />
                </Submit>
              </div>
            )}
            {kind === "join" && (
              <div className="surface orgPanel narrow">
                <p>
                  Use the account that received the invitation. You’ll review
                  the company and role before joining. Enter the invitation code
                  from your employer, not the email setup code.
                </p>
                <p>Accept within five minutes of signing in.</p>
                <Submit
                  label="Review invitation"
                  save={(f) =>
                    void run(async () => {
                      const code = text(f, "code");
                      const details = await companyPost(
                        session.current,
                        "preview",
                        { code },
                      );
                      open({ kind: "accept", code, details });
                    })
                  }
                >
                  <Code label="Invitation code" />
                </Submit>
              </div>
            )}
            {view.kind === "accept" && (
              <div className="surface orgPanel narrow">
                <Entry
                  name={view.details.company}
                  detail={view.details.domain}
                />
                <p>
                  {view.details.display_name} · {view.details.department} ·{" "}
                  {view.details.title}
                </p>
                <p>
                  Access role · <b>{role(view.details.role)}</b>
                </p>
                <p>
                  Check these details with your employer. Joining signs out your
                  other browsers.
                </p>
                <Button
                  className="solid"
                  onClick={() =>
                    void run(async () => {
                      const r = await companyPost(session.current, "accept", {
                        code: view.code,
                      });
                      await picker(
                        "Joined " +
                          r.company +
                          ". Your employee number is " +
                          r.employee_number +
                          ".",
                        false,
                        r.organisation_id,
                      );
                    })
                  }
                >
                  Accept and join
                </Button>
              </div>
            )}
            {view.kind === "directory" &&
              view.owner &&
              (active === "Onboarding" || active === "Overview") && (
                <section
                  className="surface orgPanel ownerSummary"
                  aria-label={
                    active === "Overview" ? "Company snapshot" : "Positions"
                  }
                >
                  {active === "Overview" ? (
                    <Snapshot
                      data={view.owner}
                      go={go}
                      refresh={() => void run(() => directory(view.company))}
                    />
                  ) : (
                    <>
                      {" "}
                      <Button
                        onClick={() => void run(() => manage(view.company))}
                      >
                        Manage invitations
                      </Button>
                      <details open>
                        <summary>
                          View and add positions{" "}
                          <ChevronDown size={16} aria-hidden />
                        </summary>
                        {view.owner.positions === 0 ? (
                          <p>
                            Start with a job title and department. This won’t
                            publish a vacancy or invite anyone.
                          </p>
                        ) : (
                          <>
                            {view.owner.positions > 10 && (
                              <p>
                                Showing the first 10 positions by department.
                              </p>
                            )}
                            <ul>
                              {view.owner.roles.map((item) => (
                                <li key={JSON.stringify(item)}>
                                  {item.title} · {item.department}
                                </li>
                              ))}
                            </ul>
                          </>
                        )}
                        <Submit
                          label="Create position"
                          save={(f) =>
                            void run(async () => {
                              const updated = await companyPost(
                                session.current,
                                "add-position",
                                {
                                  organisation_id: view.company.id,
                                  department: text(f, "department"),
                                  title: text(f, "title"),
                                },
                              );
                              open(
                                { ...view, owner: updated },
                                updated.added
                                  ? "Position created."
                                  : "That position already exists or was archived.",
                              );
                            })
                          }
                        >
                          <label>
                            Department
                            <input
                              required
                              name="department"
                              maxLength={80}
                              placeholder="Operations"
                            />
                          </label>
                          <label>
                            Job title
                            <input
                              required
                              name="title"
                              maxLength={100}
                              placeholder="Coordinator"
                            />
                          </label>
                        </Submit>
                      </details>
                      <button
                        className="founderInvites"
                        onClick={() => go("Settings")}
                      >
                        Invitation access <ArrowRight size={16} />
                      </button>
                    </>
                  )}
                </section>
              )}
            {view.kind === "directory" && (
              <div className="orgGrid">
                {(!founder || active === "Employees") && (
                  <div tabIndex={-1} className="surface orgPanel founderPeople">
                    <h2>People you can see</h2>
                    {view.recordCheck !== "recent" && (
                      <p className="orgNote">
                        To open agreement history or private documents, sign in
                        again and open the record within five minutes.{" "}
                        <a href={practice ? "/" : "/#security"}>
                          {practice ? "Switch role" : "Open account security"}
                        </a>
                      </p>
                    )}
                    {view.members.map((m) => (
                      <Entry
                        key={m.id}
                        name={m.name}
                        choose={
                          view.recordCheck === "recent" &&
                          (view.company.scope === "self" ||
                            (view.company.role === "hr" &&
                              view.company.scope === "directory") ||
                            (view.company.role === "root_owner" &&
                              (m.role === "employee" ||
                                m.role === "root_owner")) ||
                            (view.company.scope === "team" &&
                              m.role === view.company.role))
                            ? () => void run(() => agreements(view.company, m))
                            : undefined
                        }
                        detail={
                          (m.role ? role(m.role) : "Team member") +
                          (["roles", "directory"].includes(view.company.scope)
                            ? " · " + m.id
                            : "")
                        }
                      />
                    ))}
                    {view.members.length === 100 && (
                      <p>Showing the first 100 people.</p>
                    )}
                  </div>
                )}
                {founder && active === "Overview" && (
                  <FounderShortcuts go={go} />
                )}
                {((founder && active === "Permissions") ||
                  (!founder && view.recordCheck === "recent")) && (
                  <Permissions
                    key={view.company.id}
                    company={view.company}
                    members={view.members}
                    session={session.current}
                    lock={lock}
                  />
                )}
                <div className="dashboardDetails">
                  {view.recordCheck === "recent" &&
                    (view.company.role === "employee" ||
                      (view.company.role === "hr" &&
                        view.company.scope === "directory")) && (
                      <section className="surface orgPanel">
                        <h2>Private documents</h2>
                        {view.company.role === "employee" &&
                        view.members.length === 1 ? (
                          <Button
                            onClick={() =>
                              void run(() =>
                                documents(view.company, view.members[0]),
                              )
                            }
                          >
                            View my documents
                          </Button>
                        ) : (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              const id = new FormData(e.currentTarget).get(
                                "member",
                              );
                              const member = view.members.find(
                                (m) => m.id === id,
                              );
                              if (member)
                                void run(() => documents(view.company, member));
                            }}
                          >
                            <label>
                              Worker
                              <select required name="member" defaultValue="">
                                <option value="" disabled>
                                  Choose a person
                                </option>
                                {view.members.map((m) => (
                                  <option key={m.id} value={m.id}>
                                    {m.name} · {m.id}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <Button type="submit">View worker documents</Button>
                          </form>
                        )}
                      </section>
                    )}
                  <CompanyOverview
                    section={founder ? active : undefined}
                    ownerCheck={founder ? view.recordCheck : undefined}
                    members={view.members}
                    review={(member) =>
                      void run(() => agreements(view.company, member))
                    }
                    company={view.company}
                    session={session.current}
                    lock={lock}
                    manage={() => void run(() => manage(view.company))}
                  />
                </div>
              </div>
            )}
            {view.kind === "agreements" && (
              <section className="surface orgPanel">
                <button
                  className="link"
                  onClick={() => void run(() => directory(view.company))}
                >
                  <ArrowLeft size={16} /> Company overview
                </button>
                <h2>{view.member.name} · Agreement history</h2>
                {(view.company.role === "employee" ||
                  view.company.role === "hr" ||
                  view.member.role === view.company.role) && (
                  <Button
                    onClick={() =>
                      void run(() => documents(view.company, view.member))
                    }
                  >
                    Open private documents
                  </Button>
                )}
                {view.history.entries.length === 0 && (
                  <p>
                    {view.older
                      ? "You’ve reached the first agreement."
                      : "No agreement recorded yet."}
                  </p>
                )}
                {view.history.entries.map((entry) => (
                  <div key={entry.version} className="orgEntry">
                    <span>
                      <b>
                        {
                          {
                            employee: "Employee",
                            contractor: "Independent contractor",
                            agency: "Agency worker",
                          }[entry.relationship]
                        }{" "}
                        ·{" "}
                        {
                          {
                            open: "Open-ended",
                            fixed: "Fixed term",
                            project: "Project",
                          }[entry.term]
                        }
                      </b>
                      <small>
                        Version {entry.version} · From {entry.starts_on}
                        {entry.ends_on
                          ? " through " + entry.ends_on
                          : " · No agreed end date"}
                      </small>
                    </span>
                  </div>
                ))}
                {view.history.entries.length === 25 && (
                  <Button
                    onClick={() =>
                      void run(() =>
                        agreements(
                          view.company,
                          view.member,
                          view.history.entries.at(-1)?.version,
                        ),
                      )
                    }
                  >
                    Earlier agreements
                  </Button>
                )}
                {view.older && (
                  <Button
                    onClick={() =>
                      void run(() => agreements(view.company, view.member))
                    }
                  >
                    Latest agreements
                  </Button>
                )}
              </section>
            )}
            {view.kind === "documents" && (
              <WorkerDocuments
                company={view.company}
                member={view.member}
                data={view.data}
                session={session.current}
                run={run}
                refresh={(note) => documents(view.company, view.member, note)}
                back={() => void run(() => directory(view.company))}
              />
            )}
            {view.kind === "manage" && (
              <ManagementPanel
                session={session.current}
                lock={lock}
                sent={() =>
                  void run(() =>
                    manage(
                      view.company,
                      "Invitation sent. Ask the recipient to check their inbox.",
                    ),
                  )
                }
                view={view}
                open={open}
                change={(action, fields, msg) =>
                  void run(() => mutate(view.company, action, fields, msg))
                }
              />
            )}
          </fieldset>
        </div>
      </main>
    </>
  );
}
function ManagementPanel({
  session,
  lock,
  sent,
  view,
  open,
  change,
}: {
  session: string;
  lock: () => void;
  sent: () => void;
  view: Extract<Screen, { kind: "manage" }>;
  open: (v: Screen) => void;
  change: (
    action: "position" | "archive" | "invite" | "approve" | "cancel",
    fields: object,
    msg: string,
  ) => void;
}) {
  const { data, review, archive } = view;
  const owner = data.role === "root_owner";
  const roles =
    data.role === "security"
      ? ["manager", "hr", "admin", "security"]
      : ["employee"];
  const back = (
    <button
      className="link"
      onClick={() => open({ ...view, review: undefined, archive: undefined })}
    >
      Back to invitations
    </button>
  );
  if (archive)
    return (
      <div className="surface orgPanel narrow">
        <h2>Archive {archive.title}?</h2>
        <p>
          {archive.department} · {data.domain}
        </p>
        <p>
          This also cancels pending invitations for this position. Current staff
          keep their assignments.
        </p>
        <Button
          onClick={() =>
            change("archive", { id: archive.id }, "Position archived.")
          }
        >
          Archive and cancel invitations
        </Button>
        {back}
      </div>
    );
  if (review) {
    const job = data.positions.find((p) => p.id === review.position_id);
    return (
      <div className="surface orgPanel narrow">
        <h2>Review invitation</h2>
        <p>{data.domain}</p>
        <Entry name={review.display_name} detail={review.email} />
        <p>
          Access role · <b>{role(review.role)}</b>
        </p>
        <p>
          {job ? job.department + " · " + job.title : "Position unavailable"}
        </p>
        <p>
          Manager ·{" "}
          {view.managers.find((m) => m.id === review.manager_id)?.name}{" "}
          {review.manager_id || "None"}
        </p>
        <p>
          Proposed by {review.proposed_by || "Unknown"}
          <br />
          {review.issuer}
        </p>
        <p>Expires {new Date(review.expires_at).toLocaleString()}</p>
        {owner &&
          review.state === "requested" &&
          job &&
          review.role === "employee" && (
            <OnboardingAgent
              key={review.id}
              session={session}
              org={view.company.id}
              item={review.id}
              lock={lock}
              manual={() =>
                change(
                  "approve",
                  { id: review.id },
                  "Invitation sent. Ask the recipient to check their inbox.",
                )
              }
              sent={sent}
            />
          )}
        {owner &&
          review.state === "requested" &&
          job &&
          review.role !== "employee" && (
            <Button
              className="solid"
              onClick={() =>
                change(
                  "approve",
                  { id: review.id },
                  "Invitation sent. Ask the recipient to check their inbox.",
                )
              }
            >
              Approve and send
            </Button>
          )}
        <Button
          onClick={() => {
            if (
              window.confirm("Cancel the invitation for " + review.email + "?")
            )
              change("cancel", { id: review.id }, "Invitation cancelled.");
          }}
        >
          Cancel invitation
        </Button>
        {back}
      </div>
    );
  }
  return (
    <div className="orgGrid">
      <div className="surface orgPanel">
        <h2>Invite a team member</h2>
        <p>
          {data.domain} · {role(data.role)}
        </p>
        {data.positions.length ? (
          <Submit
            label="Propose invitation"
            save={(f) =>
              change(
                "invite",
                {
                  email: text(f, "email"),
                  display_name: text(f, "name"),
                  role: text(f, "role"),
                  position_id: text(f, "position"),
                  manager_id: text(f, "manager") || null,
                },
                "Proposal saved. The Root Owner must approve it before delivery.",
              )
            }
          >
            <label>
              Full name
              <input required name="name" maxLength={100} />
            </label>
            <label>
              Work email
              <input required type="email" name="email" />
            </label>
            <label>
              Job position
              <select name="position" required>
                {data.positions.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.department} · {p.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Access role
              <select name="role">
                {roles.map((r) => (
                  <option key={r} value={r}>
                    {role(r)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Manager membership ID (optional)
              <input
                name="manager"
                list="manager-options"
                maxLength={36}
                autoComplete="off"
              />
              <datalist id="manager-options">
                {view.managers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </datalist>
            </label>
          </Submit>
        ) : (
          <p>
            {owner
              ? "Add a position before inviting someone."
              : "Ask the Root Owner to add a position."}
          </p>
        )}
        {owner && (
          <>
            <h2>Job positions</h2>
            {data.positions.map((p) => (
              <div className="split job" key={p.id}>
                <span>
                  {p.department} · {p.title}
                </span>
                <button
                  className="link"
                  onClick={() => open({ ...view, archive: p })}
                >
                  Archive
                </button>
              </div>
            ))}
            <Submit
              label="Add position"
              save={(f) =>
                change(
                  "position",
                  {
                    department: text(f, "department"),
                    title: text(f, "title"),
                  },
                  "Position saved.",
                )
              }
            >
              <label>
                Department
                <input required maxLength={80} name="department" />
              </label>
              <label>
                Job title
                <input required maxLength={100} name="title" />
              </label>
            </Submit>
          </>
        )}
      </div>
      <div className="surface orgPanel">
        <h2>Pending invitations</h2>
        {data.pending.map((i) => (
          <Entry
            key={i.id}
            name={i.display_name}
            detail={
              role(i.role) +
              " · " +
              (i.state === "sent" ? "Sent" : "Needs approval") +
              " · " +
              i.email
            }
            choose={() => open({ ...view, review: i })}
          />
        ))}
        {!data.pending.length && <p>No open invitations.</p>}
      </div>
    </div>
  );
}
