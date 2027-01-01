import Head from "next/head";
import { useEffect, useState, useRef, type FormEvent } from "react";
import {
  Mail,
  Building2,
  MailPlus,
  Copy,
  Clock3,
  LockKeyhole,
  KeyRound,
  ShieldCheck,
  Hash,
  ArrowRight,
  Fingerprint,
  UserRound,
  Monitor,
  Eye,
  EyeOff,
  ArrowLeft,
} from "lucide-react";
import { RecoveryKit } from "../recovery-kit";
import { Brand, ThemeButton } from "../ui";
import {
  post,
  prove,
  AccessError,
  type Session,
  type Setup,
  type Challenge,
} from "../account";

const headings = {
  loading: "Checking your session…",
  login: "Welcome back",
  register: "Create your account",
  setup: "Check your inbox",
  complete: "Set up your authenticator",
  saved: "Save your recovery kit",
  rotate: "Replace recovery codes",
  keys: "Add a passkey",
  challenge: "Use your passkey",
  claim: "Recover your account",
  dispute: "Stop a recovery",
  sessions: "Account security",
};
type Screen = keyof typeof headings;
type View =
  | {
      page: Exclude<
        Screen,
        "complete" | "saved" | "challenge" | "sessions" | "rotate"
      >;
    }
  | ({ page: "complete"; deadline: number } & Setup)
  | { page: "saved"; backups: string[]; replaced?: boolean }
  | { page: "rotate"; session: string }
  | {
      page: "challenge";
      flow: Challenge;
      action:
        "key-confirm" | "login/finish" | "keys/finish" | "recovery/finish";
    }
  | { page: "sessions"; sessions: Session[] };

function Field({
  name,
  label,
  kind = "text",
  hint,
  required = true,
  initial,
}: {
  name: string;
  label: string;
  kind?: "text" | "email" | "password" | "new" | "secret" | "otp";
  hint?: string;
  required?: boolean;
  initial?: string;
}) {
  const [show, setShow] = useState(false);
  const password = kind === "password" || kind === "new";
  const Icon =
    kind === "email"
      ? Mail
      : password
        ? LockKeyhole
        : kind === "otp"
          ? Hash
          : kind === "secret"
            ? KeyRound
            : UserRound;
  return (
    <>
      <label htmlFor={name}>{label}</label>
      <div className="field">
        <Icon size={18} />
        <input
          defaultValue={initial}
          id={name}
          name={name}
          type={
            kind === "email"
              ? "email"
              : (password || kind === "secret") && !show
                ? "password"
                : "text"
          }
          placeholder={hint}
          minLength={kind === "new" ? 15 : kind === "secret" ? 64 : 1}
          maxLength={
            kind === "new"
              ? 128
              : kind === "otp"
                ? 6
                : kind === "secret"
                  ? 64
                  : name === "name"
                    ? 48
                    : 512
          }
          pattern={kind === "otp" ? "[0-9]{6}" : undefined}
          inputMode={kind === "otp" ? "numeric" : undefined}
          autoComplete={
            kind === "email"
              ? "username"
              : kind === "new"
                ? "new-password"
                : password
                  ? "current-password"
                  : kind === "otp"
                    ? "one-time-code"
                    : "off"
          }
          required={required}
          spellCheck={false}
        />
        {password && (
          <button
            className="reveal"
            aria-label={show ? "Hide password" : "Show password"}
            type="button"
            onClick={() => setShow(!show)}
          >
            {show ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        )}
      </div>
    </>
  );
}

const steps = ["register", "setup", "complete", "saved"];

function PairAuthenticator({ setup }: { setup: Setup }) {
  const [manual, setManual] = useState(false);
  const [notice, setNotice] = useState("");
  const size = setup.qr.length + 8;
  async function copyKey() {
    try {
      await navigator.clipboard.writeText(setup.key);
      setNotice("Copied. Clear your clipboard after pasting.");
    } catch {
      setNotice("Copy unavailable. Enter the key by hand.");
    }
  }
  return (
    <>
      <p>
        Link your phone for extra protection at sign-in. Open Google
        Authenticator or a similar app and tap <strong>+</strong>.
      </p>
      <div className="pairing">
        {manual ? (
          <>
            <p>
              Choose <strong>Enter a setup key</strong>. Name it EaseHR and
              choose <strong>Time based</strong>.
            </p>
            <code className="private" id="seed">
              {setup.key}
            </code>
            <button type="button" onClick={copyKey}>
              <Copy size={16} />
              Copy key
            </button>
            {notice && <p role="status">{notice}</p>}
          </>
        ) : (
          <>
            <svg
              role="img"
              aria-label="Private authenticator QR code"
              viewBox={`-4 -4 ${size} ${size}`}
              width={size * 4}
              height={size * 4}
              shapeRendering="crispEdges"
            >
              <rect x="-4" y="-4" width={size} height={size} fill="white" />
              <path
                fill="#0F1F1F"
                d={setup.qr
                  .map((row, y) =>
                    Array.from(
                      row.matchAll(/1+/g),
                      (m) => `M${m.index} ${y}h${m[0].length}v1H${m.index}z`,
                    ).join(""),
                  )
                  .join("")}
              />
            </svg>
            <p>
              Choose <strong>Scan a QR code</strong> in the app.
            </p>
          </>
        )}
        <button
          type="button"
          onClick={() => {
            setManual(!manual);
            setNotice("");
          }}
        >
          {manual ? "Hide key and show QR code" : "Can’t scan? Show setup key"}
        </button>
      </div>
      <p>
        Keep the QR code and key private. Enter the six digits your app shows
        below.
      </p>
    </>
  );
}

export default function Account() {
  const [view, setView] = useState<View>({ page: "loading" });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [journey, setJourney] = useState<"owner" | "employee" | "home">("home");
  const [addressHint, setAddressHint] = useState("");
  const [fromSecurity, setFromSecurity] = useState(false);
  const [spare, setSpare] = useState(false);
  const [factor, setFactor] = useState("totp");
  const [keyLogin, setKeyLogin] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const page = view.page;
  const step =
    view.page === "saved" && view.replaced ? 0 : steps.indexOf(page) + 1;
  const [seconds, setSeconds] = useState(0);
  function expired() {
    open(
      { page: "register" },
      "Setup expired. Remove the unfinished entry from your app and request a new email code.",
    );
  }
  useEffect(() => {
    if (view.page !== "complete") return;
    function tick() {
      if (view.page !== "complete") return;
      const left = Math.max(0, Math.ceil((view.deadline - Date.now()) / 1000));
      setSeconds(left);
      if (!left && !busy) expired();
    }
    tick();
    const timer = window.setInterval(tick, 1000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [view, busy]);
  function open(next: View, note = "") {
    setError("");
    setMessage(note);
    setView(next);
    if (page !== "loading")
      requestAnimationFrame(() => heading.current?.focus());
  }
  function login(note = "") {
    open({ page: "login" }, note);
  }
  async function refresh(afterLogin = false) {
    try {
      const list = await post("sessions");
      if (!list.sessions.some((s) => s.current)) throw new AccessError(503);
      if (
        afterLogin ||
        !["#security", "#owner-keys", "#join-keys"].includes(location.hash)
      ) {
        location.replace(
          "/companies#" +
            (journey === "owner"
              ? "register"
              : journey === "employee"
                ? "join"
                : "home"),
        );
        return;
      }
      setFromSecurity(true);
      if (location.hash === "#owner-keys" || location.hash === "#join-keys") {
        setJourney(location.hash === "#owner-keys" ? "owner" : "employee");
        setSpare(
          list.sessions.some((s) => s.current && s.method === "passkey"),
        );
        open({ page: "keys" });
        return;
      }
      open({ page: "sessions", sessions: list.sessions });
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) login();
      else {
        open({ page: "loading" });
        setError("We couldn’t check your session. Please retry.");
      }
    }
  }
  useEffect(() => {
    void refresh();
    function clear() {
      document.querySelector<HTMLFormElement>(".access form")?.reset();
      setAddressHint("");
      setView({ page: "loading" });
    }
    function restore(e: PageTransitionEvent) {
      if (e.persisted) location.reload();
    }
    window.addEventListener("pagehide", clear);
    window.addEventListener("pageshow", restore);
    return () => {
      window.removeEventListener("pagehide", clear);
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  async function run(task: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await task();
    } catch (e) {
      const status = e instanceof AccessError ? e.status : 0;
      if (
        view.page === "challenge" &&
        view.action === "key-confirm" &&
        !(e instanceof AccessError)
      ) {
        setError(
          "Key setup was interrupted. Try again with the same device before the five-minute window closes.",
        );
        return;
      }
      if (page === "challenge") {
        setFromSecurity(false);
        login();
      }
      if (page === "sessions" && status === 401) {
        login("Your session ended.");
        return;
      }
      setError(
        status === 429
          ? "Too many attempts. Wait before trying again."
          : page === "sessions"
            ? "Sign-out wasn’t confirmed. Check your connection and retry."
            : page === "challenge"
              ? "Passkey verification didn’t finish. Restart the step or contact security for recovery."
              : status === 503 || !status
                ? "We couldn’t confirm the result. Check your connection before trying again."
                : page === "login"
                  ? "Sign-in failed. Check your details and sign-in method."
                  : page === "claim" || page === "dispute"
                    ? "We couldn’t confirm this case. Contact your security team."
                    : page === "rotate"
                      ? "Check your password and use a new six-digit code. If your session expired, sign in again."
                      : "Check the details and use a fresh code. If it expired, restart setup.",
      );
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const field = (name: string) => String(data.get(name) || "");
    const password = field("password"),
      code = field("code"),
      email = field("email").trim();
    form.reset();
    void run(async () => {
      switch (view.page) {
        case "login": {
          const result = await post("login", { email, password, code });
          if ("ticket" in result)
            open({ page: "challenge", flow: result, action: "login/finish" });
          else await refresh(true);
          break;
        }
        case "register":
          setAddressHint(email);
          await post(journey === "employee" ? "employee" : "register", {
            email,
          });
          open({ page: "setup" });
          break;
        case "setup": {
          if (journey === "owner" && factor !== "totp") {
            const flow = await post("key-setup", {
              code,
              password,
              method: factor,
            });
            open({ page: "challenge", flow, action: "key-confirm" });
            break;
          }
          const started = Date.now();
          const result = await post("setup", { code });
          setSeconds(result.ttl);
          open({
            page: "complete",
            ...result,
            deadline: started + result.ttl * 1000,
          });
          break;
        }
        case "complete": {
          if (Date.now() >= view.deadline) return expired();
          const result = await post("complete", {
            code: view.ticket,
            password,
            otp: code,
          });
          open({
            page: "saved",
            backups: result.backups,
          });
          break;
        }
        case "rotate": {
          const kit = await post("codes/replace", {
            session: view.session,
            password,
            code,
          });
          setJourney("home");
          setFromSecurity(false);
          open(
            { page: "saved", backups: kit.backups, replaced: true },
            "Old codes are invalid. All browsers have been signed out.",
          );
          break;
        }
        case "keys":
          setAddressHint(email);
          open({
            page: "challenge",
            flow: await post("keys/start", {
              email,
              action: "add",
              password,
              code,
              name: field("name").trim(),
            }),
            action: "keys/finish",
          });
          break;
        case "challenge": {
          const result = await prove(view.flow, view.action);
          if ("ticket" in result) open({ ...view, flow: result });
          else if ("created" in result) {
            setKeyLogin(true);
            login(
              "Account created. Sign in with your password and the key you just verified.",
            );
          } else if ("signed_in" in result) await refresh(true);
          else if (
            ("event" in result && result.event === "passkey_added") ||
            ("state" in result && result.state === "complete")
          ) {
            if (
              "devices" in result &&
              journey === "employee" &&
              result.devices.filter((d) => !d.backupEligible).length < 2
            ) {
              setFromSecurity(false);
              setSpare(true);
              open(
                { page: "keys" },
                "Passkey saved. Use the existing passkey to approve a separate device-bound key. Synced keys don’t count toward the two required here.",
              );
              return;
            }
            setFromSecurity(false);
            setSpare(false);
            setKeyLogin(true);
            login("Passkey setup complete. Sign in with your key.");
          } else throw new AccessError(503);
          break;
        }
        case "claim":
          open({
            page: "challenge",
            flow: await post("recovery/claim", {
              password,
              code,
              case_id: field("case_id").trim(),
            }),
            action: "recovery/finish",
          });
          break;
        case "dispute": {
          const result = await post("recovery/dispute", {
            password,
            case_id: field("case_id").trim(),
          });
          login(
            result.state === "cancelled"
              ? "Recovery cancelled."
              : "Recovery stopped. Access stays blocked. Contact security.",
          );
          break;
        }
      }
    });
  }
  function link(label: string, target: View) {
    return (
      <button type="button" disabled={busy} onClick={() => open(target)}>
        {label}
      </button>
    );
  }
  const pass = (
    <Field
      name="password"
      kind="password"
      label="Password"
      hint="Enter your password"
    />
  );
  const address = (
    <Field
      name="email"
      kind="email"
      label="Work email"
      initial={addressHint}
      hint="you@company.com"
    />
  );
  const otp = (
    <Field
      name="code"
      kind="otp"
      label="Authenticator code"
      hint="6-digit code"
    />
  );
  const action = {
    loading: "",
    login: keyLogin ? "Continue with passkey" : "Sign in",
    register: "Send setup code",
    setup: "Verify setup code",
    complete: "Create account",
    saved: "",
    rotate: "Replace my codes",
    keys: "Start passkey setup",
    challenge:
      view.page === "challenge" && view.flow.stage === "create"
        ? "Register key"
        : "Verify key",
    claim: "Start supervised recovery",
    dispute: "Stop recovery",
    sessions: "",
  }[page];
  const title =
    page === "register"
      ? journey === "employee"
        ? "Join your employer"
        : "Create a company account"
      : page === "keys" && spare
        ? "Add a spare passkey"
        : view.page === "challenge" && view.flow.stage === "create"
          ? "Register a new key"
          : headings[page];
  return (
    <>
      <Head>
        <title>{title + " · EaseHR"}</title>
        <link rel="icon" href="/icon.svg" />
      </Head>
      <main className="access">
        <section>
          <header>
            <Brand />
            <ThemeButton />
          </header>
          <div className="content">
            {step > 0 && (
              <div className="signupStep">
                <span>
                  Step {step} of {steps.length}
                </span>
                {page === "complete" && (
                  <span role="timer">
                    <Clock3 size={15} />
                    Setup expires in {Math.floor(seconds / 60)}:
                    {String(seconds % 60).padStart(2, "0")}
                  </span>
                )}
              </div>
            )}
            <h1 ref={heading} tabIndex={-1}>
              {title}
            </h1>
            {message && (
              <p className="accountNote" role="status">
                {message}
              </p>
            )}
            {page === "login" && (
              <>
                <p>
                  {keyLogin
                    ? "Use your password and a passkey or physical security key."
                    : "Use your password and a six-digit authenticator code."}
                </p>
                <div className="methods">
                  {[false, true].map((key) => (
                    <button
                      key={String(key)}
                      aria-pressed={keyLogin === key}
                      disabled={busy}
                      onClick={() => {
                        setKeyLogin(key);
                        setError("");
                      }}
                    >
                      {key ? (
                        <Fingerprint size={18} />
                      ) : (
                        <ShieldCheck size={18} />
                      )}
                      {key ? "Passkey" : "Authenticator"}
                    </button>
                  ))}
                </div>
              </>
            )}
            {page === "register" && (
              <p>
                {journey === "employee"
                  ? "Use the address that received your invitation. We’ll send a separate email setup code. Keep your invitation code for after sign-in."
                  : "Verify your email, then choose how to confirm each sign-in. A password and a second factor are required."}
              </p>
            )}
            {page === "setup" && (
              <p>
                If your email is eligible, a 64-character code will arrive in
                Mailpit. Enter it within 15 minutes. Already registered? Sign in
                with your existing account.
              </p>
            )}
            {view.page === "complete" && seconds > 0 && (
              <PairAuthenticator setup={view} />
            )}
            {view.page === "saved" && (
              <RecoveryKit
                codes={view.backups}
                done={() => {
                  setKeyLogin(false);
                  login(
                    journey === "owner" && !view.replaced
                      ? "Sign in with your password and a fresh six-digit authenticator code to register your company."
                      : "Use a fresh authenticator code to sign in.",
                  );
                }}
              />
            )}
            {page === "rotate" && (
              <p>
                Enter your password and a fresh authenticator code. This
                immediately cancels your previous codes and signs out every
                browser.
              </p>
            )}
            {page === "keys" && (
              <p>
                {spare
                  ? "Have both keys ready. Use a different device for the new key."
                  : "For your first passkey, wait for a new six-digit code. For another passkey, leave the code blank and approve with an existing key."}{" "}
                After enrollment you’ll sign in with a passkey. Authenticator
                and backup codes cannot bypass it.
              </p>
            )}
            {view.page === "challenge" && (
              <p>
                {view.action === "recovery/finish"
                  ? "Use two different non-syncable keys. Register and verify each in turn. "
                  : ""}
                {view.flow.stage === "create"
                  ? "Choose a new key when prompted."
                  : view.flow.stage === "prove"
                    ? "Use the key you just registered to prove it works."
                    : "Confirm with an existing passkey."}
              </p>
            )}
            {page === "claim" && (
              <p>
                Lost all your keys? Contact HR and security first. After
                identity checks and the waiting period, use the case ID and
                private handoff code they give you.
              </p>
            )}
            {page === "dispute" && (
              <p>
                If you didn’t request recovery, stop it here and contact
                security. Your account may remain blocked.
              </p>
            )}
            {action && (
              <form key={page + error} method="post" onSubmit={submit}>
                <fieldset disabled={busy}>
                  {(page === "register" || page === "login") && address}
                  {page === "setup" && (
                    <Field name="code" kind="secret" label="Email setup code" />
                  )}
                  {page === "setup" && journey === "owner" && (
                    <div className="factorChoice">
                      <label htmlFor="factor">Second factor</label>
                      <select
                        id="factor"
                        value={factor}
                        onChange={(e) => setFactor(e.target.value)}
                      >
                        <option value="totp">Authenticator app</option>
                        <option value="passkey">Passkey</option>
                        <option value="security-key">
                          Physical security key
                        </option>
                      </select>
                      <p>
                        {factor === "totp"
                          ? "Scan a QR code with Google Authenticator or another authenticator app."
                          : (factor === "security-key"
                              ? "Use a FIDO2 key that supports a PIN or biometric check."
                              : "Use a passkey on your computer or phone.") +
                            " You’ll register and verify it within five minutes. Add a spare key after signing in. Authenticator codes won’t unlock this account."}
                      </p>
                    </div>
                  )}
                  {(page === "complete" ||
                    (page === "setup" &&
                      journey === "owner" &&
                      factor !== "totp")) && (
                    <Field
                      name="password"
                      kind="new"
                      label="New password"
                      hint="15 to 128 characters"
                    />
                  )}
                  {page === "keys" && (
                    <>
                      {address}
                      <Field name="name" label="Key name" hint="Office key" />
                    </>
                  )}
                  {(page === "claim" || page === "dispute") && (
                    <Field name="case_id" label="Case ID" />
                  )}
                  {["login", "keys", "claim", "dispute", "rotate"].includes(
                    page,
                  ) && pass}
                  {page === "claim" && (
                    <Field name="code" label="Handoff code" kind="secret" />
                  )}
                  {((page === "login" && !keyLogin) ||
                    page === "complete" ||
                    page === "rotate") &&
                    otp}
                  {page === "keys" && !spare && (
                    <Field
                      name="code"
                      label="Authenticator code for first key"
                      kind="otp"
                      required={false}
                    />
                  )}
                  <button className="primary" type="submit">
                    {busy ? "Please wait…" : action}
                    <ArrowRight size={18} />
                  </button>
                </fieldset>
              </form>
            )}
            {view.page === "sessions" && (
              <>
                <p>
                  <a className="primary companyLink" href="/companies">
                    Back to companies <ArrowRight size={18} />
                  </a>
                  Manage your sign-in methods and review active browsers.
                  Changing a security method ends all sessions.
                </p>
                <div className="paths">
                  <button
                    disabled={busy}
                    onClick={() => {
                      setSpare(
                        view.sessions.some(
                          (s) => s.current && s.method === "passkey",
                        ),
                      );
                      open({ page: "keys" });
                    }}
                  >
                    <Fingerprint size={19} />
                    Add a passkey
                    <ArrowRight size={16} />
                  </button>
                  {view.sessions
                    .filter((s) => s.current && s.method === "totp")
                    .map((s) => (
                      <button
                        disabled={busy}
                        key={s.id}
                        onClick={() => open({ page: "rotate", session: s.id })}
                      >
                        <ShieldCheck size={19} />
                        Replace recovery codes
                        <ArrowRight size={16} />
                      </button>
                    ))}
                </div>
                {view.sessions.map((s, i) => (
                  <div className="sessionRow" key={i}>
                    <Monitor size={20} />
                    <div>
                      <b>
                        {s.browser}
                        {s.current ? " · This browser" : ""}
                      </b>
                      <small>
                        {s.method === "totp" ? "Authenticator" : "Passkey"} ·
                        Expires {new Date(s.expires).toLocaleString()}
                      </small>
                    </div>
                  </div>
                ))}
                {(["logout", "logout-all"] as const).map((k) => (
                  <button
                    key={k}
                    className={k === "logout" ? "primary" : "back"}
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        const r = await post(k);
                        if (!r.signed_out) throw new AccessError(503);
                        history.replaceState(history.state, "", "/");
                        setFromSecurity(false);
                        login("Signed out.");
                      })
                    }
                  >
                    {k === "logout" ? "Sign out" : "Sign out everywhere"}
                  </button>
                ))}
              </>
            )}
            {error && <p role="alert">{error}</p>}
            {page === "loading" && error && (
              <button
                className="back"
                disabled={busy}
                onClick={() => void run(refresh)}
              >
                Retry
              </button>
            )}
            <div className="options">
              {page === "login" ? (
                <>
                  <div className="paths">
                    <button
                      disabled={busy}
                      onClick={() => {
                        setJourney("owner");
                        setSpare(false);
                        open({ page: "register" });
                      }}
                    >
                      <Building2 size={20} />
                      Create a company account
                      <ArrowRight size={16} />
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        setJourney("employee");
                        open({ page: "register" });
                      }}
                    >
                      <MailPlus size={20} />
                      Join with an invitation
                      <ArrowRight size={16} />
                    </button>
                  </div>
                  <div>
                    {link("Add a passkey", { page: "keys" })} ·{" "}
                    {link("Lost your keys?", { page: "claim" })}
                  </div>
                </>
              ) : null}
              {page === "register" && (
                <>
                  <button
                    disabled={busy}
                    onClick={() =>
                      login(
                        journey === "employee"
                          ? "Sign in with your invited address to review your invitation."
                          : "Sign in to continue company registration.",
                      )
                    }
                  >
                    I already have an account
                  </button>
                  {link("I have an email setup code", { page: "setup" })}
                </>
              )}
              {page === "claim" &&
                link("I didn’t request recovery", { page: "dispute" })}
              {fromSecurity &&
                ["keys", "rotate", "challenge"].includes(page) && (
                  <a
                    className="back"
                    href="/#security"
                    onClick={(event) => {
                      event.preventDefault();
                      location.replace("/#security");
                      location.reload();
                    }}
                  >
                    Back to account security
                  </a>
                )}
              {!fromSecurity &&
                !["sessions", "saved", "loading", "login"].includes(page) && (
                  <button
                    disabled={busy}
                    onClick={() => {
                      setAddressHint("");
                      setJourney("home");
                      setSpare(false);
                      login();
                    }}
                  >
                    <ArrowLeft size={15} /> Back to sign in
                  </button>
                )}
            </div>
          </div>
          <footer>
            <LockKeyhole size={14} />
            Local account access
          </footer>
        </section>
        <aside aria-hidden="true" />
      </main>
    </>
  );
}
