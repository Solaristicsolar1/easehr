import Head from "next/head";
import { useEffect, useState, useRef, type FormEvent } from "react";
import {
  Mail,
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
import { Brand, ThemeButton } from "../ui";
import {
  post,
  prove,
  AccessError,
  type Session,
  type Challenge,
} from "../account";

const headings = {
  loading: "Checking your session…",
  login: "Welcome back",
  register: "Create your account",
  setup: "Check your inbox",
  complete: "Set up your authenticator",
  saved: "Save your backup codes",
  keys: "Add a passkey",
  challenge: "Use your passkey",
  claim: "Recover your account",
  dispute: "Stop a recovery",
  sessions: "Signed-in browsers",
};
type Screen = keyof typeof headings;
type View =
  | { page: Exclude<Screen, "complete" | "saved" | "challenge" | "sessions"> }
  | { page: "complete"; ticket: string; key: string }
  | { page: "saved"; user_id: string; backups: string[] }
  | {
      page: "challenge";
      flow: Challenge;
      action: "login/finish" | "keys/finish" | "recovery/finish";
    }
  | { page: "sessions"; sessions: Session[] };

function Field({
  name,
  label,
  kind = "text",
  hint,
  required = true,
}: {
  name: string;
  label: string;
  kind?: "text" | "email" | "password" | "new" | "secret" | "otp";
  hint?: string;
  required?: boolean;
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

export default function Account() {
  const [view, setView] = useState<View>({ page: "loading" });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [keyLogin, setKeyLogin] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const page = view.page;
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
  async function refresh() {
    try {
      const list = await post("sessions");
      if (!list.sessions.some((s) => s.current)) throw new AccessError(503);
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
      if (page === "challenge") login();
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
          else await refresh();
          break;
        }
        case "register":
          await post("register", { email });
          open({ page: "setup" });
          break;
        case "setup": {
          const result = await post("setup", { code });
          open({ page: "complete", ticket: result.ticket, key: result.key });
          break;
        }
        case "complete": {
          const result = await post("complete", {
            code: view.ticket,
            password,
            otp: code,
          });
          open({
            page: "saved",
            user_id: result.user_id,
            backups: result.backups,
          });
          break;
        }
        case "keys":
          open({
            page: "challenge",
            flow: await post("keys/start", {
              uid: field("uid").trim(),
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
          else if ("signed_in" in result) await refresh();
          else if (
            ("event" in result && result.event === "passkey_added") ||
            ("state" in result && result.state === "complete")
          ) {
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
    view.page === "challenge" && view.flow.stage === "create"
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
                <p>Sign in to your EaseHR account.</p>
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
                Use your work email. You’ll need an authenticator app to finish
                setup.
              </p>
            )}
            {page === "setup" && (
              <p>
                If your email is eligible, a 64-character code will arrive in
                Mailpit. Enter it within 15 minutes.
              </p>
            )}
            {view.page === "complete" && (
              <>
                <p>
                  Add a time-based account in your authenticator app. Enter this
                  private key manually within 10 minutes.
                </p>
                <code className="private" id="seed">
                  {view.key}
                </code>
              </>
            )}
            {view.page === "saved" && (
              <>
                <p>
                  Save these once-only codes and your account ID in a password
                  manager. You’ll need the ID to add a passkey.
                </p>
                <code className="private" id="uid">
                  {view.user_id}
                </code>
                <div className="codes">
                  {view.backups.map((code, i) => (
                    <code key={i}>{code}</code>
                  ))}
                </div>
                <button
                  className="primary"
                  onClick={() =>
                    login(
                      "Wait for a fresh authenticator code before signing in.",
                    )
                  }
                >
                  I’ve saved my codes
                </button>
              </>
            )}
            {page === "keys" && (
              <p>
                Use a fresh authenticator code for your first key. After that,
                use an existing key. Passkeys replace authenticator and backup
                codes for sign-in. Keep a spare physical key.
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
                  {page === "complete" && (
                    <Field
                      name="password"
                      kind="new"
                      label="New password"
                      hint="15 to 128 characters"
                    />
                  )}
                  {page === "keys" && (
                    <>
                      <Field name="uid" label="Account ID" />
                      <Field name="name" label="Key name" hint="Office key" />
                    </>
                  )}
                  {(page === "claim" || page === "dispute") && (
                    <Field name="case_id" label="Case ID" />
                  )}
                  {["login", "keys", "claim", "dispute"].includes(page) && pass}
                  {page === "claim" && (
                    <Field name="code" label="Handoff code" kind="secret" />
                  )}
                  {((page === "login" && !keyLogin) || page === "complete") &&
                    otp}
                  {page === "keys" && (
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
                    Choose company <ArrowRight size={18} />
                  </a>
                  Review where you’re signed in. Browser names are estimates.
                </p>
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
                  <div>
                    New to EaseHR?{" "}
                    {link("Create account", { page: "register" })}
                  </div>
                  <div>
                    {link("Add a passkey", { page: "keys" })} ·{" "}
                    {link("Lost your keys?", { page: "claim" })}
                  </div>
                </>
              ) : null}
              {page === "register" &&
                link("I already have a code", { page: "setup" })}
              {page === "claim" &&
                link("I didn’t request recovery", { page: "dispute" })}
              {!["sessions", "saved", "loading", "login"].includes(page) && (
                <button disabled={busy} onClick={() => login()}>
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
