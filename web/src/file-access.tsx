import { useState } from "react";
import { FolderLock } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";

const options = [
  ["policies", "Company policies"],
  [
    "policy_monitor",
    "Let the local supervisor check pending policies and recommend the next reviewer",
  ],
  [
    "policy_search",
    "Allow keyword and local semantic search of eligible policies",
  ],
  [
    "policy_ai",
    "Allow Gemini to review fictional questions and policy excerpts after reader confirmation",
  ],
  ["cvs", "Candidate CVs for assigned HR reviewers"],
  ["photos", "Private profile photos"],
  ["directory_photos", "Show photos people choose to share in the directory"],
] as const;

type Choice = (typeof options)[number][0];
type Rules = Record<Choice, boolean> & { version: number };

export function FileAccess({
  company,
  session,
  lock,
}: {
  company: Company;
  session: string;
  lock: () => void;
}) {
  const [saved, setSaved] = useState<Rules>();
  const [draft, setDraft] = useState<Rules>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const changed = options.some(([key]) => saved?.[key] !== draft?.[key]);

  function toggle(key: Choice, enabled: boolean) {
    if (!draft) return;
    const next = { ...draft, [key]: enabled };
    if (!next.policies) next.policy_monitor = false;
    if (!next.policies) next.policy_search = false;
    if (!next.policy_search) next.policy_ai = false;
    if (!next.photos) next.directory_photos = false;
    setDraft(next);
    setNotice("");
  }

  async function request(update?: Rules) {
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "file-access", {
        organisation_id: company.id,
        action: update ? "configure" : "view",
        ...update,
      });
      const data: Rules = await response.json();
      if (
        !Number.isInteger(data.version) ||
        options.some(([key]) => typeof data[key] !== "boolean")
      )
        throw new Error();
      setSaved(data);
      setDraft(data);
      if (update) setNotice("File permissions saved.");
    } catch (error) {
      setSaved(undefined);
      setDraft(undefined);
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Could not confirm permissions. Reload to check for changes or sign in again with your authenticator.",
        );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface orgPanel" aria-label="File permissions">
      <div className="split">
        <h2>File permissions</h2>
        <FolderLock size={20} aria-hidden />
      </div>
      <p>
        Enable the policy library for {company.name}. Policy search runs
        locally. Optional AI answers send selected text to Google and may use
        paid quota. Enable only for a fictional practice company. Existing
        employee documents keep their current rules.
      </p>
      <fieldset disabled={busy} aria-busy={busy}>
        {draft ? (
          <>
            {options.map(([key, label]) => {
              const child =
                key === "policy_monitor" ||
                key === "policy_search" ||
                key === "policy_ai" ||
                key === "directory_photos";
              if (
                (key === "policy_monitor" && !draft.policies) ||
                (key === "policy_search" && !draft.policies) ||
                (key === "policy_ai" && !draft.policy_search) ||
                (key === "directory_photos" && !draft.photos)
              )
                return null;
              return (
                <label
                  key={key}
                  className={
                    "reportCheck fileChoice" + (child ? " dependentChoice" : "")
                  }
                >
                  <input
                    type="checkbox"
                    checked={draft[key]}
                    onChange={(event) => toggle(key, event.target.checked)}
                  />
                  {label}
                </label>
              );
            })}
            <div className="actions">
              <Button
                className="solid"
                disabled={!changed}
                onClick={() => request(draft)}
              >
                Save file permissions
              </Button>
              {changed && (
                <Button onClick={() => setDraft(saved)}>Discard changes</Button>
              )}
            </div>
          </>
        ) : (
          <Button onClick={() => request()}>Review file permissions</Button>
        )}
      </fieldset>
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
