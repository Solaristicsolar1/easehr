import { Vacancies } from "./vacancies";
import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";

const sample =
  "Hire a remote Python developer to maintain APIs for a farm inventory app. They should know Python and PostgreSQL.";
export type Draft = {
  title: string;
  summary: string;
  responsibilities: string[];
  requirements: string[];
  questions: string[];
};

function valid(d: Draft) {
  return (
    d &&
    typeof d.title === "string" &&
    typeof d.summary === "string" &&
    [d.responsibilities, d.requirements, d.questions].every(
      (group) =>
        Array.isArray(group) && group.every((item) => typeof item === "string"),
    )
  );
}

function message(error: unknown) {
  if (error instanceof AccessError) {
    switch (error.status) {
      case 400:
        return "Use fictional job details only. Remove contact details, links and markup.";
      case 403:
        return "Check the selected provider, make sure this company is enabled for drafting and sign in again with your HR passkey.";
      case 429:
        return "Draft limit reached. Wait a minute before retrying. The company also has a daily limit.";
      case 503:
        return "Drafting is unavailable. Ask the server administrator to check AI settings.";
    }
  }
  return "No usable draft came back. Review the brief or try again later.";
}

export function VacancyDraft({
  company,
  session,
  lock,
}: {
  company: Company;
  session: string;
  lock: () => void;
}) {
  const [provider, setProvider] = useState("gemini");
  const [brief, setBrief] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [draft, setDraft] = useState<Draft>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  function change(value: string) {
    setBrief(value);
    setConfirmed(false);
    setDraft(undefined);
    setNotice("");
  }
  async function generate() {
    if (!confirmed || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setDraft(undefined);
    setNotice("");
    try {
      const response = await companyRequest(
        session,
        "vacancy-draft",
        {
          organisation_id: company.id,
          action: "draft",
          fictional: confirmed,
          provider,
          brief: brief.trim(),
        },
        controller.signal,
      );
      const data: Draft = await response.json();
      if (controller.signal.aborted) return;
      if (!valid(data)) throw new Error();
      setDraft(data);
      setNotice(
        "Draft generated and validated. Ready for HR review. Nothing has been published.",
      );
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof AccessError && e.status === 401) lock();
      else setNotice(message(e));
    } finally {
      active.current = null;
      setBusy(false);
      setConfirmed(false);
    }
  }
  return (
    <>
      {company.role === "hr" && (
        <section
          className="surface orgPanel vacancy"
          aria-label="Vacancy drafting"
        >
          <div className="split">
            <h2>Draft a vacancy</h2>
            <Sparkles size={20} aria-hidden />
          </div>
          <p>
            Describe the role at {company.name}. Only the job brief goes to the
            selected AI provider. Check what you enter. Leave out real names,
            CVs and internal details.
          </p>
          <fieldset disabled={busy}>
            <label>
              AI provider configured by your administrator
              <select
                value={provider}
                onChange={(event) => {
                  setProvider(event.target.value);
                  change(brief);
                }}
              >
                <option value="gemini">Gemini</option>
                <option value="groq">Groq</option>
              </select>
            </label>
            <label>
              Job brief
              <textarea
                rows={5}
                maxLength={1500}
                value={brief}
                onChange={(e) => change(e.target.value)}
                autoComplete="off"
                spellCheck={false}
              />
            </label>
            <div className="split">
              <button
                type="button"
                className="link"
                disabled={!!brief}
                onClick={() => change(sample)}
              >
                Use example
              </button>
              <span>{brief.length} / 1,500</span>
            </div>
            <label className="reportCheck">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              I confirm this brief is fictional and can be sent to{" "}
              {provider === "groq" ? "Groq" : "Gemini"}.
            </label>
            <Button
              className="solid draftAction"
              disabled={!confirmed || brief.trim().length < 15}
              onClick={generate}
            >
              {busy ? "Drafting…" : "Generate draft"}
            </Button>
            {brief && (
              <button className="link" type="button" onClick={() => change("")}>
                Clear brief and draft
              </button>
            )}
          </fieldset>
          {notice && <p role="status">{notice}</p>}
          {draft && (
            <article aria-label="Private preview">
              <h3>{draft.title}</h3>
              <p>{draft.summary}</p>
              <h4>Responsibilities</h4>
              <ul>
                {draft.responsibilities.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
              <h4>Requirements</h4>
              {draft.requirements.length ? (
                <ul>
                  {draft.requirements.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              ) : (
                <p>None supplied.</p>
              )}
              {draft.questions.length > 0 && (
                <>
                  <h4>Questions for HR</h4>
                  <ul>
                    {draft.questions.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </>
              )}
              <p>
                Check every detail against your brief and company policy.
                Leaving this company view clears the preview.
              </p>
            </article>
          )}
        </section>
      )}
      <Vacancies
        company={company}
        session={session}
        lock={lock}
        draft={draft}
      />
    </>
  );
}
