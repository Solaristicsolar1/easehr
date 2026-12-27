import { useId, useState } from "react";
import { Button } from "./ui";

const stages = {
  reviewed: "Reviewed",
  hold: "On hold",
  draft: "Interview draft",
  approved: "Interview approved",
};
type Stage = keyof typeof stages;

const deliveryLabels = {
  accepted: "Accepted by Mailpit",
  failed: "Send failed",
  unknown: "Delivery unconfirmed",
};
const noticeLabels = {
  confirmation: "Confirmation",
  reminder: "Reminder",
  alternatives: "New time request",
  cancellation: "Cancellation",
};
type Schedule = {
  generation: number;
  overdue: boolean;
  notices: {
    kind: keyof typeof noticeLabels;
    outcome: keyof typeof deliveryLabels | "queued" | "obsolete";
    due: string;
  }[];
  state:
    "waiting" | "proposed" | "confirmed" | "declined" | "expired" | "cancelled";
  zone: string | null;
  first: string | null;
  second: string | null;
  starts_at: string | null;
};
export type Review = {
  schedule?: Schedule | null;
  conflict?: boolean;
  deliveries: {
    attempt: number;
    version: number;
    outcome: keyof typeof deliveryLabels;
    started_at: string;
    finished_at: string | null;
  }[];
  stage: Stage;
  version: number;
  receipt?: string;
  content: { note: string; invitation: string | null };
  history: { version: number; stage: Stage; recorded_at: string }[];
};

function InterviewTimes({
  schedule,
  busy,
  save,
  conflict,
}: {
  schedule: Schedule;
  busy: boolean;
  save: (change: object) => void;
  conflict?: boolean;
}) {
  const [change, setChange] = useState<"alternatives" | "cancel" | null>(null);
  const active =
    !["declined", "cancelled"].includes(schedule.state) &&
    (!schedule.starts_at || Date.parse(schedule.starts_at) > Date.now());
  const group = useId();
  const [slot, setSlot] = useState("");
  function display(instant: string) {
    const date = new Date(instant);
    const options: Intl.DateTimeFormatOptions = {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short",
    };
    let candidate;
    try {
      candidate = date.toLocaleString(undefined, {
        ...options,
        timeZone: schedule.zone ?? "UTC",
      });
    } catch {
      candidate = date.toUTCString() + " (zone unavailable)";
    }
    return (
      <time dateTime={instant}>
        {date.toLocaleString(undefined, options)}
        <small>Candidate · {candidate}</small>
      </time>
    );
  }
  return (
    <div className="interviewTimes">
      {schedule.overdue && (
        <p role="status">
          <strong>HR follow-up needed</strong> · No reply within 48 hours.
        </p>
      )}
      {schedule.state === "cancelled" && (
        <p role="status">Interview cancelled. The time is available again.</p>
      )}
      {schedule.state === "waiting" && (
        <p>Waiting for the candidate’s reply.</p>
      )}
      {schedule.state === "expired" && <p>The reply window has closed.</p>}
      {schedule.state === "declined" && (
        <p role="status">Candidate declined the invitation.</p>
      )}
      {schedule.starts_at && (
        <>
          <h5>Interview confirmed · 30 minutes</h5>
          {display(schedule.starts_at)}
          <p>The candidate can check this time using their code.</p>
        </>
      )}
      {schedule.state === "proposed" && (
        <>
          <h5>Candidate accepted · Choose a time</h5>
          <p>
            30 minutes in your local time. Candidate time zone is{" "}
            {schedule.zone}.
          </p>
          <fieldset disabled={busy}>
            <legend>Proposed start times</legend>
            {[schedule.first, schedule.second].map(
              (value) =>
                value && (
                  <label key={value} className="reportCheck">
                    <input
                      type="radio"
                      name={group}
                      checked={slot === value}
                      onChange={() => setSlot(value)}
                    />
                    {display(value)}
                  </label>
                ),
            )}
          </fieldset>
          {conflict && (
            <p role="alert">
              That time has passed or overlaps another interview. Choose a
              different time.
            </p>
          )}
          <Button
            disabled={busy || !slot || !!change}
            className="solid"
            onClick={() =>
              save({
                action: "book",
                generation: schedule.generation,
                chosen: slot,
                confirmed: true,
              })
            }
          >
            Confirm interview time
          </Button>
        </>
      )}
      {schedule.notices.length > 0 && (
        <div className="followUp">
          <strong>Mailpit updates</strong>
          {schedule.notices.map((n) => (
            <p key={n.kind}>
              {noticeLabels[n.kind]} ·{" "}
              {n.outcome === "queued"
                ? Date.parse(n.due) > Date.now()
                  ? new Date(n.due).toLocaleString()
                  : "Queued"
                : n.outcome === "obsolete"
                  ? "Skipped"
                  : deliveryLabels[n.outcome]}
            </p>
          ))}
          <small>Refresh applications to check delivery.</small>
        </div>
      )}
      {active &&
        (change ? (
          <div className="followUp">
            <strong>
              {change === "cancel"
                ? "Cancel this interview?"
                : "Request two new times?"}
            </strong>
            <p>
              {change === "cancel"
                ? "This ends the invitation and queues a cancellation message."
                : "This retires the old code and sends a new seven-day reply code through Mailpit."}
              {schedule.starts_at
                ? " The reserved time will be released immediately."
                : ""}
            </p>
            <div className="inline">
              <Button
                disabled={busy}
                className="solid"
                onClick={() =>
                  save({
                    action: change,
                    generation: schedule.generation,
                    confirmed: true,
                  })
                }
              >
                {change === "cancel"
                  ? "Confirm cancellation"
                  : "Confirm new request"}
              </Button>
              <Button disabled={busy} onClick={() => setChange(null)}>
                Go back
              </Button>
            </div>
          </div>
        ) : (
          <div className="inline">
            {(schedule.state !== "waiting" || schedule.overdue) && (
              <Button disabled={busy} onClick={() => setChange("alternatives")}>
                {schedule.starts_at
                  ? "Reschedule interview"
                  : "Request new times"}
              </Button>
            )}
            <Button disabled={busy} onClick={() => setChange("cancel")}>
              Cancel interview
            </Button>
          </div>
        ))}
    </div>
  );
}

export function Interview({
  review,
  name,
  email,
  title,
  busy,
  withdrawn,
  save,
}: {
  review: Review | null;
  name: string;
  email: string;
  title: string;
  busy: boolean;
  withdrawn: boolean;
  save: (change: object) => void;
}) {
  const [edit, setEdit] = useState<"note" | "draft" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [consent, setConsent] = useState(false);
  const last = review?.deliveries[0];
  const eligible = /@example\.(com|org|net)$/i.test(email);
  const canSend =
    eligible && (!last || (last.outcome === "failed" && last.attempt < 3));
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
              <h5>Interview invitation{!approved ? " · Unsent" : ""}</h5>
              <p className="reportBody invitationBody" dir="auto">
                {review.content.invitation}
              </p>
            </>
          )}
        </>
      )}
      {last && review && (
        <div className="mailpitHistory">
          <p role="status">
            <strong>{deliveryLabels[last.outcome]}</strong> · Version{" "}
            {last.version}
          </p>
          <p>
            {last.outcome === "accepted"
              ? "Captured locally. Further sends are blocked."
              : last.outcome === "unknown"
                ? "Check Mailpit. Another send is blocked because the first may have arrived."
                : last.attempt >= 3
                  ? "Three attempts used. Further sends are blocked."
                  : "Check that Mailpit is running before trying again."}
          </p>
          <details>
            <summary>Delivery history</summary>
            <ol>
              {review.deliveries.map((d) => (
                <li key={d.attempt}>
                  {deliveryLabels[d.outcome]} · v{d.version} ·{" "}
                  <time dateTime={d.started_at}>
                    {new Date(d.started_at).toLocaleString()}
                  </time>
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}
      {review?.schedule && !withdrawn && !edit && (
        <InterviewTimes
          key={review.schedule.generation}
          schedule={review.schedule}
          save={save}
          busy={busy}
          conflict={review.conflict}
        />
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
              approval. Any associated booking and reply code will stop working.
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
            <>
              {!last && (
                <p role="status">
                  Approved for interview. No invitation has been sent.
                </p>
              )}
              {!eligible && (
                <p>
                  Mailpit practice requires an address at example.com,
                  example.org or example.net.
                </p>
              )}
              {canSend && (
                <div className="mailpitSend">
                  <label className="reportCheck">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={consent}
                      onChange={(e) => setConsent(e.target.checked)}
                    />
                    <span>
                      Send the invitation and a private 7-day reply code to{" "}
                      <bdi>{email}</bdi> in local Mailpit.
                    </span>
                  </label>
                  <Button
                    className="solid"
                    disabled={busy || !consent}
                    onClick={() =>
                      save({
                        action: "send",
                        confirmed: consent,
                        attempt: (last?.attempt ?? 0) + 1,
                        receipt: review.receipt,
                      })
                    }
                  >
                    {last ? "Retry in Mailpit" : "Send to Mailpit"}
                  </Button>
                </div>
              )}
            </>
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
                setConsent(false);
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
