import { CircleCheck, CircleX, Circle, Activity } from "lucide-react";
import { stages } from "./draft-stream";

const labels = [
  "Generate vacancy",
  "Validate fields",
  "Prepare HR review",
  "Recheck access",
];
const details = [
  "draft_vacancy",
  "Check structure and length",
  "Hand off the draft",
  "Confirm your HR permissions",
];

export function DraftRun({
  times,
  busy,
  success,
  provider,
  finished,
}: {
  finished: boolean;
  times: number[];
  busy: boolean;
  success: boolean;
  provider: string;
}) {
  const count = times.length - (finished ? 1 : 0);
  const active = success ? stages.length : Math.max(0, count - 1);
  return (
    <section className="draftRun" aria-label="Agent run">
      <header>
        <strong>Agent run</strong>
        <span>{provider === "groq" ? "Groq" : "Gemini"} · LangGraph</span>
      </header>
      <ol>
        {stages.map((id, i) => {
          const state =
            i < active
              ? "Done"
              : i > active
                ? busy
                  ? "Waiting"
                  : "Skipped"
                : busy
                  ? "Running"
                  : "Stopped";
          const Icon =
            state === "Done"
              ? CircleCheck
              : state === "Running"
                ? Activity
                : state === "Stopped"
                  ? CircleX
                  : Circle;
          const duration =
            times[i + 1] === undefined ? null : times[i + 1] - times[i];
          return (
            <li key={id} data-state={state}>
              <Icon size={18} aria-hidden />
              <div>
                {labels[i]}
                <small>{details[i]}</small>
              </div>
              <div>
                {state}
                {duration !== null && (
                  <small>
                    {duration < 1000
                      ? duration + " ms"
                      : (duration / 1000).toFixed(1) + " s"}
                  </small>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
