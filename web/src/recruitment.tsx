import { CalendarClock, Sparkles } from "lucide-react";
import { Button } from "./ui";
import type { Draft } from "./vacancy-draft";

export type Summary = {
  applications: number;
  unreviewed: number;
  drafts: number;
  proposals: number;
  overdue: number;
  upcoming: number;
  next_start: string | null;
};

export const guidance = {
  check_reply:
    "An invitation has gone unanswered for 48 hours. Check delivery before requesting new times.",
  choose_time:
    "The candidate offered times. Check your calendar before confirming a slot.",
  review_invitation:
    "Check the invitation and the evidence. Approve it only if you are ready to invite the candidate.",
  read_application:
    "Read the new application against the job requirements before recording a decision.",
};

type Vacancy = {
  guidance?: keyof typeof guidance;
  vacancy_id: string;
  content: { title: string };
  status: string;
  summary?: Summary;
};

export function Recruitment({
  rows,
  open,
  draft,
}: {
  rows: Vacancy[];
  open: (id: string) => void;
  draft?: Draft;
}) {
  const assigned = rows.flatMap((row) =>
    row.summary ? [{ ...row, stats: row.summary }] : [],
  );
  const total = (key: Exclude<keyof Summary, "next_start">) =>
    assigned.reduce((sum, row) => sum + row.stats[key], 0);
  const actions = assigned
    .flatMap(({ vacancy_id, content, stats, guidance: recommendation }) => {
      const tasks = [
        stats.overdue &&
          `${stats.overdue} overdue ${stats.overdue === 1 ? "reply" : "replies"}`,
        stats.proposals && `${stats.proposals} awaiting a time choice`,
        stats.drafts &&
          `${stats.drafts} interview ${stats.drafts === 1 ? "draft" : "drafts"}`,
        stats.unreviewed && `${stats.unreviewed} to review`,
      ].filter(Boolean);
      return tasks.length
        ? [
            {
              vacancy_id,
              content,
              tasks,
              overdue: stats.overdue,
              recommendation,
            },
          ]
        : [];
    })
    .sort((a, b) => b.overdue - a.overdue);
  const upcoming = assigned
    .flatMap((row) =>
      row.stats.next_start
        ? [{ ...row, start: new Date(row.stats.next_start) }]
        : [],
    )
    .sort((a, b) => a.start.getTime() - b.start.getTime());
  const next = upcoming[0];
  return (
    <section className="hiringOverview" aria-label="Recruitment dashboard">
      <h3>Recruitment dashboard</h3>
      <p>
        On this page · {rows.length}{" "}
        {rows.length === 1 ? "vacancy" : "vacancies"} ·{" "}
        {rows.filter((r) => r.status === "pending").length} awaiting owner
        approval
      </p>
      {assigned.length ? (
        <>
          <p>Your assigned listings · Applications from the last 90 days</p>
          <dl>
            {(
              [
                ["Applications", total("applications")],
                ["Unreviewed", total("unreviewed")],
                ["Upcoming interviews", total("upcoming")],
                ["Overdue replies", total("overdue")],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {next && (
            <div className="hiringRow">
              <CalendarClock size={20} aria-hidden />
              <div>
                <strong>
                  Next interview · <bdi>{next.content.title}</bdi>
                </strong>
                <p>
                  <time dateTime={next.start.toISOString()}>
                    {next.start.toLocaleString(undefined, {
                      dateStyle: "medium",
                      timeStyle: "long",
                    })}
                  </time>
                </p>
              </div>
              <Button onClick={() => open(next.vacancy_id)}>
                Open interview vacancy
              </Button>
            </div>
          )}
          <h4>Needs your attention</h4>
          {actions.length === 0 && (
            <p>No new reviews, drafts, proposed times or overdue replies.</p>
          )}
          {actions.map((row) => (
            <div className="hiringRow" key={row.vacancy_id}>
              <div>
                <strong dir="auto">{row.content.title}</strong>
                <p>{row.tasks.join(" · ")}</p>
                {row.recommendation && guidance[row.recommendation] && (
                  <div className="hiringAdvice">
                    <strong>
                      <Sparkles size={15} aria-hidden /> Recruitment agent · HR
                      review required
                    </strong>
                    <p>{guidance[row.recommendation]}</p>
                  </div>
                )}
              </div>
              <Button onClick={() => open(row.vacancy_id)}>Open vacancy</Button>
            </div>
          ))}
        </>
      ) : (
        <p>No approved listings assigned to you on this page.</p>
      )}
      {draft && draft.questions.length > 0 && (
        <details>
          <summary>
            <Sparkles size={16} aria-hidden /> AI questions for your unsaved
            draft · <bdi>{draft.title}</bdi>
          </summary>
          <ul>
            {draft.questions.map((question, index) => (
              <li key={index}>{question}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
