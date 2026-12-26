import { useState } from "react";
import { Button } from "./ui";

const stages = {
  reviewed: "Reviewed",
  hold: "On hold",
  draft: "Interview draft",
  approved: "Interview approved",
};
type Stage = keyof typeof stages;

export type Review = {
  stage: Stage;
  version: number;
  receipt?: string;
  content: { note: string; invitation: string | null };
  history: { version: number; stage: Stage; recorded_at: string }[];
};

export function Interview({
  review,
  name,
  title,
  busy,
  withdrawn,
  save,
}: {
  review: Review | null;
  name: string;
  title: string;
  busy: boolean;
  withdrawn: boolean;
  save: (change: object) => void;
}) {
  const [edit, setEdit] = useState<"note" | "draft" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const draft = review?.stage === "draft";
  const approved = review?.stage === "approved";
  const seed =
    review?.content.invitation ??
    `Hello ${name},\n\nThank you for applying for the ${title} role. We would like to invite you to an interview. Please share two times that work for you, including your time zone. We will confirm the meeting details with you.\n\nRecruitment team`;
  return (
    <section className="interview" aria-label={`Review for ${name}`}>
      <div className="inline">
        <strong>{review ? stages[review.stage] : "New application"}</strong>
        {review && <span>Version {review.version}</span>}
      </div>
      {review && !edit && (
        <>
          <h5>Private review note</h5>
          <p className="reportBody" dir="auto">
            {review.content.note}
          </p>
          {review.content.invitation && (
            <>
              <h5>Interview invitation · Unsent</h5>
              <p className="reportBody invitationBody" dir="auto">
                {review.content.invitation}
              </p>
            </>
          )}
        </>
      )}
      {withdrawn ? (
        <p>This vacancy was withdrawn. Reviews are read-only.</p>
      ) : edit ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            for (const field of event.currentTarget.querySelectorAll(
              "textarea",
            )) {
              if (!field.value.trim()) {
                field.setCustomValidity("Enter some text before saving.");
                field.reportValidity();
                return;
              }
            }
            const form = new FormData(event.currentTarget);
            const stage = edit === "draft" ? "draft" : form.get("stage");
            save({
              action: "review",
              stage,
              content: {
                note: form.get("note"),
                ...(edit === "draft"
                  ? { invitation: form.get("invitation") }
                  : {}),
              },
            });
          }}
        >
          {edit === "note" && (
            <label>
              Candidate stage
              <select
                name="stage"
                defaultValue={review?.stage === "hold" ? "hold" : "reviewed"}
              >
                <option value="reviewed">Reviewed</option>
                <option value="hold">On hold</option>
              </select>
            </label>
          )}
          <label>
            Private review note
            <textarea
              onInput={(e) => e.currentTarget.setCustomValidity("")}
              required
              name="note"
              defaultValue={review?.content.note}
              maxLength={500}
              rows={3}
              placeholder="Record job-related evidence or a question for HR."
            />
          </label>
          {edit === "draft" && (
            <label>
              Interview invitation
              <textarea
                onInput={(e) => e.currentTarget.setCustomValidity("")}
                required
                name="invitation"
                defaultValue={seed}
                rows={9}
                maxLength={1200}
              />
            </label>
          )}
          {edit === "note" && (approved || draft) && (
            <p>
              Saving a new review retires the current invitation and any
              approval.
            </p>
          )}
          <p>
            Only the assigned reviewer can see these notes. Nothing will be
            sent.
          </p>
          <div className="inline">
            <Button disabled={busy} className="solid" type="submit">
              {edit === "draft" ? "Save invitation draft" : "Save review"}
            </Button>
            <Button disabled={busy} onClick={() => setEdit(null)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <>
          {draft && (
            <label className="reportCheck">
              <input
                type="checkbox"
                disabled={busy}
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              I checked this candidate and the saved invitation. Approval will
              not send email.
            </label>
          )}
          {approved && (
            <p role="status">
              Approved for interview. No invitation has been sent.
            </p>
          )}
          <div className="inline">
            {draft && (
              <Button
                className="solid"
                disabled={busy || !confirmed}
                onClick={() =>
                  save({
                    action: "approve",
                    confirmed,
                    receipt: review.receipt,
                  })
                }
              >
                Approve interview
              </Button>
            )}
            {(draft || review?.stage === "reviewed") && (
              <Button
                disabled={busy}
                onClick={() => {
                  setConfirmed(false);
                  setEdit("draft");
                }}
              >
                {draft ? "Edit draft" : "Draft invitation"}
              </Button>
            )}
            <Button
              disabled={busy}
              onClick={() => {
                setConfirmed(false);
                setEdit("note");
              }}
            >
              {!review
                ? "Start review"
                : approved || draft
                  ? "Reopen review"
                  : "Update review"}
            </Button>
          </div>
        </>
      )}
      {review && (
        <details>
          <summary>
            Review history{review.version > 10 ? " · Latest 10" : ""}
          </summary>
          <ol>
            {review.history.map((entry) => (
              <li key={entry.version}>
                {stages[entry.stage]} · v{entry.version} ·{" "}
                <time dateTime={entry.recorded_at}>
                  {new Date(entry.recorded_at).toLocaleString()}
                </time>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}
