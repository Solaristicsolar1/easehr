import { useEffect, useState } from "react";
import { Workflow } from "lucide-react";
import { Button } from "./ui";
import { companyRequest } from "./company";
import { AccessError } from "./account";

const modes = {
  disabled: ["Disabled", "Keep invitations manual."],
  observe: ["Observe", "Count pending employee invitations."],
  suggest: [
    "Suggest",
    "Look up onboarding policies when asked. Delivery stays manual.",
  ],
  approval: [
    "Approval required",
    "Check policies on request. Send only after you approve a specific invitation.",
  ],
  autonomous: [
    "Autonomous checks",
    "Look up policies locally when you open a proposal. Each email still needs your approval.",
  ],
} as const;
type Mode = keyof typeof modes;
type Info = { mode: Mode; revision: number; pending: number | null };
type Hit = {
  title: string;
  version: number;
  quote: string;
  first_line: number;
  last_line: number;
  citation: { file_id: string; start: number; end: number };
};
type Report = Info & { status: string; matches: Hit[]; sentence?: string };

export function OnboardingAgent({
  org,
  session,
  lock,
  item,
  manual,
  sent,
  manage,
}: {
  org: string;
  session: string;
  lock: () => void;
  item?: string;
  manual?: () => void;
  sent?: () => void;
  manage?: () => void;
}) {
  const [info, setInfo] = useState<Info>();
  const [report, setReport] = useState<Report>();
  const [busy, setBusy] = useState(true);
  const [notice, setNotice] = useState("");
  const [semantic, setSemantic] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [delivered, setDelivered] = useState(false);
  async function run(
    action: string,
    fields: object = {},
    signal?: AbortSignal,
  ) {
    setBusy(true);
    setNotice("");
    setConfirmed(false);
    if (action !== "send") setReport(undefined);
    try {
      const response = await companyRequest(
        session,
        "onboarding-agent",
        { organisation_id: org, action, ...fields },
        signal,
      );
      const result = await response.json();
      if (signal?.aborted) return;
      if (action === "send") {
        if (result.sent !== true) throw new Error();
        setDelivered(true);
        sent?.();
        return;
      }
      if (
        !Object.hasOwn(modes, result.mode) ||
        !Number.isInteger(result.revision)
      )
        throw new Error();
      setInfo(result);
      if (action === "check" || action === "answer") setReport(result);
      if (action === "configure") setNotice("Onboarding settings saved.");
      if (action === "view" && item && result.mode === "autonomous")
        await run("check", { id: item }, signal);
    } catch (e) {
      if (signal?.aborted) return;
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      setInfo(undefined);
      setReport(undefined);
      setNotice(
        action === "send"
          ? "Delivery could not be confirmed. Check the invitation list and inbox before trying again."
          : "Check access and refresh. If five minutes have passed, sign in again.",
      );
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    void run("view", {}, controller.signal);
    return () => controller.abort();
  }, [org, session, item]);
  const fallback = (
    <Button className="solid" onClick={manual}>
      Approve and send
    </Button>
  );
  if (item && info?.mode === "disabled") return fallback;
  return (
    <section
      className={item ? "inviteAgent" : "surface orgPanel inviteAgent"}
      aria-label="Onboarding agent"
    >
      <h2>
        <Workflow size={19} aria-hidden /> Onboarding agent
      </h2>
      {notice && <p role="status">{notice}</p>}
      {busy && <p role="status">Checking access…</p>}
      {!busy && !info && (
        <Button onClick={() => void run("view")}>Refresh access</Button>
      )}
      {info && (
        <fieldset disabled={busy || delivered}>
          <p>
            <strong>{modes[info.mode][0]}</strong> · {modes[info.mode][1]}
          </p>
          {item &&
            (info.mode === "observe" || info.mode === "suggest") &&
            fallback}
          {!item && (
            <>
              {info.pending !== null && (
                <p>Employee invitations awaiting approval · {info.pending}</p>
              )}
              <form
                key={info.revision}
                onSubmit={(e) => {
                  e.preventDefault();
                  void run("configure", {
                    mode: new FormData(e.currentTarget).get("mode"),
                    revision: info.revision,
                  });
                }}
              >
                <label>
                  Onboarding mode
                  <select name="mode" defaultValue={info.mode}>
                    {Object.entries(modes).map(([mode, [label]]) => (
                      <option value={mode} key={mode}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <p>
                  Autonomous checks can read matching policies. Only the Root
                  Owner can approve delivery. Privileged invitations stay
                  manual.
                </p>
                <Button type="submit" className="solid">
                  Save onboarding mode
                </Button>
              </form>
              <Button onClick={manage}>Open invitations</Button>
            </>
          )}
          {item && info.mode !== "observe" && (
            <>
              <label className="inviteChoice">
                <input
                  type="checkbox"
                  checked={semantic}
                  onChange={(e) => {
                    setSemantic(e.target.checked);
                    setReport(undefined);
                    setConfirmed(false);
                  }}
                />
                Use vector search if configured
              </label>
              <Button onClick={() => void run("check", { id: item, semantic })}>
                Check onboarding policies
              </Button>
              {report && (
                <>
                  {report.sentence && (
                    <p>
                      <strong>Policy answer</strong> {report.sentence}
                    </p>
                  )}
                  {!report.matches.length && (
                    <p>
                      {report.status === "unavailable"
                        ? "Policy search or the model is unavailable. Check your company settings."
                        : "No verified answer. Ask HR before proceeding."}
                    </p>
                  )}
                  {report.matches.map((h) => (
                    <blockquote
                      key={h.citation.file_id + ":" + h.citation.start}
                    >
                      <strong>
                        {h.title} · v{h.version} · Lines {h.first_line}–
                        {h.last_line}
                      </strong>
                      <p>{h.quote}</p>
                    </blockquote>
                  ))}
                  {report.status === "sources" && report.matches.length > 0 && (
                    <>
                      <label className="inviteChoice">
                        <input
                          type="checkbox"
                          checked={confirmed}
                          onChange={(e) => setConfirmed(e.target.checked)}
                        />
                        These excerpts are fictional and may be sent to Gemini
                        for a cited answer.
                      </label>
                      <Button
                        disabled={!confirmed}
                        onClick={() =>
                          void run("answer", {
                            id: item,
                            semantic,
                            fictional: true,
                            citations: report.matches.map((h) => h.citation),
                          })
                        }
                      >
                        Ask about these policies
                      </Button>
                    </>
                  )}
                </>
              )}
              {(info.mode === "approval" || info.mode === "autonomous") && (
                <>
                  <p>
                    Review the address and position above. Policy suggestions
                    never approve access.
                  </p>
                  <Button
                    className="solid"
                    onClick={() =>
                      void run("send", {
                        id: item,
                        revision: info.revision,
                        confirmed: true,
                      })
                    }
                  >
                    Approve and send invitation link
                  </Button>
                </>
              )}
            </>
          )}
        </fieldset>
      )}
    </section>
  );
}
