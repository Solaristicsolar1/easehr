import { Recruitment, type Summary } from "./recruitment";
import { Applicants } from "./applicants";
import { useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company } from "./company";
import { Button } from "./ui";
import type { Draft } from "./vacancy-draft";

const arrangements = {
  onsite: "On site",
  hybrid: "Hybrid",
  remote: "Remote",
  field: "Field",
};
const terms = {
  permanent: "Permanent",
  fixed: "Fixed term",
  contractor: "Contractor",
  internship: "Internship",
};
const reasons = {
  duties: "Clarify the duties",
  criteria: "Review the requirements",
  terms: "Check the work arrangement or contract",
  deadline: "Change the closing date",
};
const states = {
  pending: "Awaiting approval",
  approved: "Approved privately",
  returned: "Returned to HR",
  withdrawn: "Approval withdrawn",
};
type Content = Omit<Draft, "questions"> & {
  location: string;
  arrangement: keyof typeof arrangements;
  engagement: keyof typeof terms;
};
type Row = {
  summary?: Summary;
  vacancy_id: string;
  version: number;
  receipt: string;
  status: keyof typeof states;
  reason: keyof typeof reasons | null;
  content: Content;
  closes_on: string;
  expired: boolean;
  publication?: {
    company: string;
    listing: string;
    published_at: string;
    assigned: boolean;
    mode: "none" | "optional" | "required" | null;
    note_required: boolean;
    country: string;
  };
  submitted_at: string;
  decided_at: string | null;
  withdrawn_at: string | null;
};
type Editor = {
  id: string;
  version: number;
  content?: Draft | Content;
  closing?: string;
};
type Decision = {
  row: Row;
  action: "approve" | "return" | "withdraw" | "publish";
};
const verbs = {
  publish: "Publish to careers",
  approve: "Approve privately",
  return: "Return to HR",
  withdraw: "Withdraw approval",
};

function lines(form: FormData, key: string) {
  return String(form.get(key))
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}
function fields(form: FormData) {
  return {
    title: form.get("title"),
    summary: form.get("summary"),
    location: form.get("location"),
    arrangement: form.get("arrangement"),
    engagement: form.get("engagement"),
    responsibilities: lines(form, "responsibilities"),
    requirements: lines(form, "requirements"),
  };
}

export function Vacancies({
  company,
  session,
  lock,
  draft,
}: {
  company: Company;
  session: string;
  lock: () => void;
  draft?: Draft;
}) {
  const hr = company.role === "hr";
  const [editor, edit] = useState<Editor>();
  const [decision, decide] = useState<Decision>();
  const [rows, setRows] = useState<Row[]>();
  const [history, setHistory] = useState(false);
  const [next, setNext] = useState<string>();
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const c = editor?.content;
  function start(content?: Draft | Content, row?: Row) {
    edit({
      id: row?.vacancy_id ?? crypto.randomUUID(),
      version: (row?.version ?? 0) + 1,
      content,
      closing: row?.closes_on,
    });
    setNotice("");
  }
  async function request(action: string, body: object = {}) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "vacancies", {
        organisation_id: company.id,
        action,
        ...body,
      });
      const data = await response.json();
      setRows(data.items);
      setHistory(action !== "list");
      setNext(data.next);
      edit(undefined);
      decide(undefined);
      if (action === "submit")
        setNotice("Submitted for Root Owner review. The vacancy is private.");
      if (action === "approve")
        setNotice("Approved. Nothing has been published.");
      if (action === "return") setNotice("Returned to HR for revision.");
      if (action === "publish")
        setNotice(
          "Published on the local careers portal. Anyone with access to the portal can read it.",
        );
      if (action === "withdraw") setNotice("Approval withdrawn.");
    } catch (error) {
      setRows(undefined);
      decide(undefined);
      if (error instanceof AccessError && error.status === 401) {
        edit(undefined);
        lock();
        return;
      }
      setNotice(
        error instanceof AccessError && error.status === 400
          ? "Check the fields. Use plain text without links, contact details or markup."
          : "Could not confirm this request. Check access, dates and the latest version. Intake needs an application key and CV uploads need file permission. A fresh passkey sign-in may be needed.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      className="surface orgPanel vacancyReview"
      aria-label="Vacancy reviews"
    >
      <div className="split">
        <h2 id="vacancy-reviews" tabIndex={-1}>
          Vacancy reviews
        </h2>
        <ClipboardCheck size={20} aria-hidden />
      </div>
      <p>
        {hr
          ? "Write a vacancy here or edit a generated preview. Only the submitted details are saved."
          : "Check each fictional vacancy before approving it or returning it to HR."}{" "}
        Approval keeps it private until the Root Owner publishes it.
      </p>
      <fieldset disabled={busy} aria-busy={busy}>
        {editor ? (
          <form
            key={editor.id}
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              const content = fields(form);
              if (
                !content.responsibilities.length ||
                [content.responsibilities, content.requirements].some(
                  (group) =>
                    group.length > 5 || group.some((line) => line.length > 240),
                )
              ) {
                setNotice(
                  "Include at least one responsibility. Use up to five lines per list and 240 characters per line.",
                );
                return;
              }
              void request("submit", {
                vacancy_id: editor.id,
                version: editor.version,
                content,
                closes_on: form.get("closes_on"),
                reviewed: form.has("reviewed"),
              });
            }}
          >
            <h3>Review version {editor.version}</h3>
            {c && "questions" in c && c.questions.length > 0 && (
              <p>
                Resolve the questions in the preview before submitting. Only the
                fields below go to the owner.
              </p>
            )}
            <label>
              Job title
              <input
                name="title"
                required
                maxLength={100}
                defaultValue={c?.title}
              />
            </label>
            <label>
              Role summary
              <input
                name="summary"
                required
                maxLength={240}
                defaultValue={c?.summary}
              />
            </label>
            <label>
              Work location or eligible region
              <input
                name="location"
                required
                maxLength={100}
                defaultValue={c && "location" in c ? c.location : ""}
              />
            </label>
            <div className="policyDates">
              <label>
                Work arrangement
                <select
                  name="arrangement"
                  required
                  defaultValue={c && "arrangement" in c ? c.arrangement : ""}
                >
                  <option value="">Choose arrangement</option>
                  {Object.entries(arrangements).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Engagement type
                <select
                  name="engagement"
                  required
                  defaultValue={c && "engagement" in c ? c.engagement : ""}
                >
                  <option value="">Choose type</option>
                  {Object.entries(terms).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Closing date (UTC)
              <input
                type="date"
                name="closes_on"
                required
                defaultValue={editor.closing}
              />
            </label>
            <p>
              Choose tomorrow or a later date within 365 days. Use one item per
              line in each list, up to five items of 240 characters each.
            </p>
            <label>
              Responsibilities
              <textarea
                rows={4}
                name="responsibilities"
                required
                maxLength={1204}
                defaultValue={c?.responsibilities.join("\n")}
              />
            </label>
            <label>
              Requirements (optional)
              <textarea
                rows={3}
                name="requirements"
                maxLength={1204}
                defaultValue={c?.requirements.join("\n")}
              />
            </label>
            <label className="reportCheck">
              <input type="checkbox" required name="reviewed" />I reviewed these
              fictional details and resolved any open questions.
            </label>
            <div className="inline">
              <Button type="submit" className="solid">
                Submit vacancy
              </Button>
              <Button
                onClick={() => {
                  edit(undefined);
                  setNotice("");
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <>
            <div className="inline">
              {hr && <Button onClick={() => start()}>Write a vacancy</Button>}
              {hr && draft && (
                <Button className="solid" onClick={() => start(draft)}>
                  Edit generated draft
                </Button>
              )}
              <Button onClick={() => request("list")}>
                {!rows
                  ? "Open reviews"
                  : history
                    ? "All vacancies"
                    : "Refresh vacancies"}
              </Button>
              {rows && (
                <Button
                  onClick={() => {
                    setRows(undefined);
                    decide(undefined);
                    setNotice("");
                  }}
                >
                  Hide reviews
                </Button>
              )}
            </div>
            {hr && rows && !history && (
              <Recruitment
                rows={rows}
                draft={draft}
                open={(vacancy_id) => request("history", { vacancy_id })}
              />
            )}
            {rows?.length === 0 && <p>No vacancies to review.</p>}
            {rows?.map((row, index) => {
              const { vacancy_id, version, receipt, content, status } = row;
              const portal = row.publication
                ? "http://127.0.0.1:8001/careers/" + row.publication.company
                : undefined;
              const current = !history || index === 0;
              return (
                <article className="policyItem" key={receipt}>
                  <h3>{content.title}</h3>
                  <p>
                    <strong>
                      {row.publication && status === "approved"
                        ? row.expired
                          ? "Listing expired"
                          : "Published"
                        : states[status]}
                    </strong>{" "}
                    · v{version} · {row.expired ? "Closed" : "Closes"}{" "}
                    {row.closes_on} UTC
                  </p>
                  {portal && row.publication && (
                    <p>
                      Published{" "}
                      {new Date(row.publication.published_at).toLocaleString()}{" "}
                      · {row.publication.country}
                      {status === "approved" && !row.expired && (
                        <>
                          {" "}
                          ·{" "}
                          <a href={portal} target="_blank" rel="noreferrer">
                            Company careers
                          </a>{" "}
                          ·{" "}
                          <a
                            href={portal + "/" + row.publication.listing}
                            target="_blank"
                            rel="noreferrer"
                          >
                            View job
                          </a>
                          <button
                            type="button"
                            className="link"
                            onClick={async () => {
                              try {
                                await navigator.clipboard.writeText(
                                  portal + "/" + row.publication?.listing,
                                );
                                setNotice(
                                  "Local job link copied. It works on this computer only.",
                                );
                              } catch {
                                setNotice("Copy the address from View job.");
                              }
                            }}
                          >
                            Copy job link
                          </button>
                        </>
                      )}
                    </p>
                  )}
                  {row.publication && (
                    <p>
                      {row.publication.mode
                        ? "Intake settings · " +
                          {
                            none: "No CV",
                            optional: "Optional CV",
                            required: "Required CV",
                          }[row.publication.mode] +
                          " · " +
                          (row.publication.note_required
                            ? "Note required"
                            : "Note optional")
                        : "Applications closed"}
                    </p>
                  )}
                  {hr && history && row.publication?.assigned && (
                    <Applicants
                      org={company.id}
                      listing={row.publication.listing}
                      title={content.title}
                      withdrawn={status === "withdrawn"}
                      session={session}
                      lock={lock}
                    />
                  )}
                  {row.reason && (
                    <p>Requested change · {reasons[row.reason]}</p>
                  )}
                  <p>
                    {content.location} · {arrangements[content.arrangement]} ·{" "}
                    {terms[content.engagement]}
                  </p>
                  {!history ? (
                    <Button onClick={() => request("history", { vacancy_id })}>
                      Review versions
                    </Button>
                  ) : (
                    <>
                      <p>{content.summary}</p>
                      <h4>Responsibilities</h4>
                      <ul>
                        {content.responsibilities.map((line, i) => (
                          <li key={i}>{line}</li>
                        ))}
                      </ul>
                      <h4>Requirements</h4>
                      {content.requirements.length ? (
                        <ul>
                          {content.requirements.map((line, i) => (
                            <li key={i}>{line}</li>
                          ))}
                        </ul>
                      ) : (
                        <p>None specified.</p>
                      )}
                      <p className="policyMeta">
                        Submitted {new Date(row.submitted_at).toLocaleString()}
                        {row.decided_at &&
                          " · Reviewed " +
                            new Date(row.decided_at).toLocaleString()}
                        {row.withdrawn_at &&
                          " · Withdrawn " +
                            new Date(row.withdrawn_at).toLocaleString()}
                      </p>
                      {current &&
                        hr &&
                        ["returned", "withdrawn"].includes(status) &&
                        version < 25 && (
                          <Button onClick={() => start(content, row)}>
                            Revise vacancy
                          </Button>
                        )}
                      {current && !hr && decision?.row.receipt === receipt ? (
                        <form
                          className="policyConfirm"
                          onSubmit={(event) => {
                            event.preventDefault();
                            const form = new FormData(event.currentTarget);
                            void request(decision.action, {
                              vacancy_id,
                              version,
                              receipt,
                              ...(decision.action === "publish"
                                ? {
                                    confirmed: form.has("confirmed"),
                                    cv_mode: form.get("cv_mode") || null,
                                    note_required:
                                      form.get("note_required") === "yes",
                                    country: String(
                                      form.get("country"),
                                    ).toUpperCase(),
                                  }
                                : {}),
                              ...(decision.action === "return"
                                ? { reason: form.get("reason") }
                                : {}),
                            });
                          }}
                        >
                          <p>
                            {verbs[decision.action]} · {content.title} · v
                            {version}
                          </p>
                          {decision.action === "publish" && (
                            <>
                              <p>
                                Anyone who can reach the careers server can read
                                this job and the company name. Only the HR
                                author can review applications. CV uploads
                                require company CV permissions and a running
                                scanner.
                              </p>
                              <label>
                                Country code (two letters)
                                <input
                                  name="country"
                                  required
                                  pattern="[A-Za-z]{2}"
                                  maxLength={2}
                                  placeholder="NG"
                                />
                              </label>
                              <label>
                                Application settings
                                <select name="cv_mode" defaultValue="">
                                  <option value="">Applications closed</option>
                                  <option value="none">
                                    Accept applications without CVs
                                  </option>
                                  <option value="optional">
                                    Accept an optional CV
                                  </option>
                                  <option value="required">Require a CV</option>
                                </select>
                              </label>
                              <label>
                                Candidate note
                                <select name="note_required" defaultValue="no">
                                  <option value="no">Optional</option>
                                  <option value="yes">Required</option>
                                </select>
                              </label>
                              <label className="reportCheck">
                                <input
                                  name="confirmed"
                                  type="checkbox"
                                  required
                                />
                                I checked this version and authorise public
                                display of these fictional details.
                              </label>
                            </>
                          )}
                          {decision.action === "withdraw" &&
                            row.publication && (
                              <p>
                                This removes the job from the portal and
                                disables its link.
                              </p>
                            )}
                          {decision.action === "return" && (
                            <label>
                              Requested change
                              <select required name="reason" defaultValue="">
                                <option value="">Choose a reason</option>
                                {Object.entries(reasons).map(([key, label]) => (
                                  <option key={key} value={key}>
                                    {label}
                                  </option>
                                ))}
                              </select>
                            </label>
                          )}
                          <div className="inline">
                            <Button className="solid" type="submit">
                              Confirm decision
                            </Button>
                            <Button onClick={() => decide(undefined)}>
                              Cancel
                            </Button>
                          </div>
                        </form>
                      ) : (
                        current &&
                        !hr && (
                          <div className="inline">
                            {status === "pending" && (
                              <>
                                {!row.expired && (
                                  <Button
                                    onClick={() =>
                                      decide({ row, action: "approve" })
                                    }
                                  >
                                    {verbs.approve}
                                  </Button>
                                )}
                                <Button
                                  onClick={() =>
                                    decide({ row, action: "return" })
                                  }
                                >
                                  {verbs.return}
                                </Button>
                              </>
                            )}
                            {status === "approved" &&
                              !row.expired &&
                              !row.publication && (
                                <Button
                                  className="solid"
                                  onClick={() =>
                                    decide({ row, action: "publish" })
                                  }
                                >
                                  {verbs.publish}
                                </Button>
                              )}
                            {status === "approved" && (
                              <Button
                                onClick={() =>
                                  decide({ row, action: "withdraw" })
                                }
                              >
                                {verbs.withdraw}
                              </Button>
                            )}
                          </div>
                        )
                      )}
                    </>
                  )}
                </article>
              );
            })}
            {next && (
              <Button onClick={() => request("list", { after: next })}>
                Next vacancies
              </Button>
            )}
          </>
        )}
      </fieldset>
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
