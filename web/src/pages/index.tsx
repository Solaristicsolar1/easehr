import Head from "next/head";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Mail,
  MailCheck,
  ShieldCheck,
  Moon,
  Sun,
  CircleHelp,
  ChevronDown,
  Check,
  LockKeyhole,
  ArrowLeft,
  RefreshCw,
  CircleAlert,
} from "lucide-react";
import { ApiError, verify } from "../api";

const titles = {
  request: "Verify your email",
  resend: "Check your inbox",
  confirm: "Confirm your email",
  done: "Email verified",
};
type Step = keyof typeof titles;
export default function Home() {
  const [step, setStep] = useState<Step>("request");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [wait, setWait] = useState(0);
  const [dark, setDark] = useState(false);
  const token = useRef("");
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    function sync() {
      if (!document.documentElement.dataset.theme) setDark(media.matches);
    }
    sync();
    media.addEventListener("change", sync);
    if (location.hash) {
      const value =
        new URLSearchParams(location.hash.slice(1)).get("token") || "";
      history.replaceState(null, "", location.pathname);
      if (/^[a-f0-9]{64}$/.test(value)) {
        token.current = value;
        setStep("confirm");
      } else setError("This link is incomplete. Request a new link below.");
    }
    setReady(true);
    return () => media.removeEventListener("change", sync);
  }, []);
  useEffect(() => {
    if (wait) {
      const id = setTimeout(() => setWait(wait - 1), 1000);
      return () => clearTimeout(id);
    }
  }, [wait]);
  function change(next: Step) {
    token.current = "";
    setStep(next);
    setError("");
    requestAnimationFrame(() => heading.current?.focus());
  }
  async function submit() {
    if (!ready || busy || wait || step === "done") return;
    setBusy(true);
    setError("");
    try {
      await verify(step, step === "confirm" ? token.current : email);
      if (step === "confirm") change("done");
      else {
        change("resend");
        setWait(30);
      }
    } catch (e) {
      const failure = e instanceof ApiError ? e : new ApiError(503);
      setError(failure.message);
      setWait(failure.retryAfter);
    } finally {
      setBusy(false);
    }
  }
  const Icon = {
    request: Mail,
    confirm: ShieldCheck,
    resend: MailCheck,
    done: Check,
  }[step];
  return (
    <>
      <Head>
        <link rel="icon" href="/icon.svg" />
        <title>{titles[step]} · EaseHR</title>
      </Head>
      <main>
        <section>
          <header>
            <div className="brand">
              <svg
                viewBox="0 0 36 36"
                width="36"
                height="36"
                fill="currentColor"
                aria-hidden="true"
              >
                <path d="M3 12C3 6 7 3 13 3h21c0 6-4 9-10 9zm0 11c0-6 4-9 10-9h15c0 6-4 9-10 9zm0 2h29c0 5-4 9-10 9H12c-5 0-9-4-9-9Z" />
              </svg>
              EaseHR
            </div>
            <button
              className="theme"
              aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
              onClick={() => {
                document.documentElement.dataset.theme = dark
                  ? "light"
                  : "dark";
                setDark(!dark);
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
          </header>
          <div className="content">
            <div className="symbol">
              <Icon size={30} />
            </div>
            <h1 tabIndex={-1} ref={heading}>
              {titles[step]}
            </h1>
            <p>
              {step === "request" ? (
                "Enter your work email and we’ll send you a secure link to verify your address."
              ) : step === "resend" ? (
                <>
                  If <strong>{email}</strong> is eligible, you’ll receive a
                  verification link. Check your spam folder too.
                </>
              ) : step === "confirm" ? (
                "Only confirm if you requested this link. If you didn’t, close this page."
              ) : (
                "Your email address is confirmed. You can close this page and return to EaseHR."
              )}
            </p>
            {step !== "done" && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void submit();
                }}
              >
                {step === "request" && (
                  <>
                    <label htmlFor="email">Work email</label>
                    <div className="field">
                      <Mail size={19} />
                      <input
                        type="email"
                        autoComplete="email"
                        required
                        id="email"
                        readOnly={busy}
                        maxLength={254}
                        placeholder="you@company.com"
                        value={email}
                        onChange={(e) => {
                          setEmail(e.target.value);
                          setError("");
                        }}
                      />
                    </div>
                  </>
                )}
                {error && (
                  <p role="alert">
                    <CircleAlert size={18} />
                    {error}
                  </p>
                )}
                <button
                  className="primary"
                  disabled={!ready || busy || wait > 0}
                >
                  {busy
                    ? "Please wait…"
                    : wait
                      ? "Try again in " + wait + "s"
                      : step === "request"
                        ? "Send verification link"
                        : step === "confirm"
                          ? "Confirm email"
                          : "Resend link"}
                  {step === "resend" ? (
                    <RefreshCw size={18} />
                  ) : (
                    <ArrowRight size={20} />
                  )}
                </button>
                {step !== "request" && (
                  <button
                    type="button"
                    className="back"
                    onClick={() => change("request")}
                    disabled={busy}
                  >
                    <ArrowLeft size={16} />
                    {step === "confirm"
                      ? "Request a new link"
                      : "Change email address"}
                  </button>
                )}
              </form>
            )}
            <noscript>Please enable JavaScript to verify your email.</noscript>
            {step !== "done" && (
              <details>
                <summary>
                  <CircleHelp size={17} />
                  Need help?
                  <ChevronDown size={15} />
                </summary>
                <p>
                  Use the email address your organisation has on file. Open the
                  newest link in your inbox. If it still doesn’t work, contact
                  your HR team.
                </p>
              </details>
            )}
          </div>
          <footer>
            <LockKeyhole size={14} />
            Secure email verification
          </footer>
        </section>
        <aside aria-hidden="true" />
      </main>
    </>
  );
}
