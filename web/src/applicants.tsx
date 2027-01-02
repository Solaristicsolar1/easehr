import { useState } from "react";
import { companyRequest } from "./company";
import { AccessError } from "./account";
import { Interview, type Review } from "./interview";
import { Button } from "./ui";

type Applicant = {
  id: string;
  name: string;
  email: string;
  note: string;
  submitted_at: string;
  has_cv: boolean;
  review: Review | null;
};

type Evidence = {
  mode: "manual" | "terms" | "semantic";
  items: {
    requirement: string;
    source: null | { page: number; quote: string; kind: "terms" | "related" };
  }[];
};

function EvidenceReview({ report }: { report: Evidence }) {
  const [checked, setChecked] = useState(false);
  return (
    <section className="policyAnswer cvEvidence" aria-label="CV evidence">
      <h4>CV evidence</h4>
      {report.mode === "manual" ? (
        <p>
          Review the PDF manually. The job needs listed requirements and the CV
          needs readable text within the size and page limits.
        </p>
      ) : (
        <>
          <p>
            {report.mode === "semantic"
              ? "Local AI and keyword search"
              : "Keyword search only"}{" "}
            · Check each passage in the original PDF. A mention alone does not
            prove a skill.
          </p>
          {report.items.map(({ requirement, source }, index) => (
            <div className="policyItem" key={index}>
              <h5 dir="auto">{requirement}</h5>
              {source ? (
                <>
                  <p className="policyMeta">
                    <strong>Page {source.page}</strong> ·{" "}
                    {source.kind === "terms"
                      ? "Shared wording"
                      : "Related wording"}
                  </p>
                  <blockquote dir="auto">{source.quote}</blockquote>
                  <p>
                    Verify the context and the applicant’s own contribution.
                  </p>
                </>
              ) : (
                <p>
                  No passage found. Ask for an example before drawing a
                  conclusion.
                </p>
              )}
            </div>
          ))}
          <label className="reportCheck">
            <input
              type="checkbox"
              checked={checked}
              onChange={(e) => setChecked(e.target.checked)}
            />{" "}
            I checked the original CV. Show follow-up questions.
          </label>
          {checked && (
            <div className="policyItem">
              <h5>Interview notes</h5>
              <p>
                Private draft for this view. Nothing has been sent or saved.
              </p>
              <ul>
                {report.items.map(({ requirement, source }, index) => (
                  <li key={index}>
                    <bdi>{requirement}</bdi> —{" "}
                    {source
                      ? "What did you personally contribute, and what was the outcome?"
                      : "Could you share a relevant example or similar experience?"}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export function Applicants({
  org,
  listing,
  title,
  withdrawn,
  session,
  lock,
}: {
  org: string;
  listing: string;
  title: string;
  withdrawn: boolean;
  session: string;
  lock: () => void;
}) {
  const [items, setItems] = useState<Applicant[]>();
  const [next, setNext] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState<{ id: string; data: Evidence }>();
  const [reading, setReading] = useState<string>();
  async function save(item: Applicant, change: object) {
    setNotice("");
    setBusy(true);
    try {
      const response = await companyRequest(session, "applications", {
        organisation_id: org,
        listing_id: listing,
        application_id: item.id,
        version: item.review?.version ?? 0,
        ...change,
      });
      const data = await response.json();
      const review: Review =
        item.review && "action" in change && change.action === "send"
          ? { ...item.review, deliveries: data.deliveries }
          : item.review &&
              "action" in change &&
              ["book", "alternatives", "cancel"].includes(String(change.action))
            ? { ...item.review, conflict: false, ...data }
            : data;
      setItems((previous) =>
        previous?.map((row) => (row.id === item.id ? { ...row, review } : row)),
      );
    } catch (error) {
      setReport(undefined);
      setItems(undefined);
      setNext(undefined);
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Could not confirm the change. Reopen applications to check the latest version. Changes need an authenticator sign-in within five minutes.",
        );
    } finally {
      setBusy(false);
    }
  }
  async function load(application?: string, after?: string, evidence = false) {
    if (!application || evidence) setReport(undefined);
    setReading(evidence ? application : undefined);
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "applications", {
        organisation_id: org,
        listing_id: listing,
        ...(application
          ? {
              action: evidence ? "evidence" : "download",
              application_id: application,
            }
          : { action: "list", after }),
      });
      if (application && evidence) {
        setReport({ id: application, data: await response.json() });
      } else if (application) {
        if (response.headers.get("content-type") !== "application/octet-stream")
          throw new Error();
        const url = URL.createObjectURL(await response.blob());
        const a = document.createElement("a");
        a.href = url;
        a.download = "candidate-cv.pdf";
        a.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 30000);
        setNotice(
          "Download requested. Treat the PDF as an untrusted attachment.",
        );
      } else {
        const data = await response.json();
        setItems(data.items);
        setNext(data.next);
      }
    } catch (error) {
      setItems(undefined);
      setNext(undefined);
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Unable to open applications. Check your session, permissions and file scanner.",
        );
    } finally {
      setReading(undefined);
      setBusy(false);
    }
  }
  return (
    <section aria-label="Private applications" className="policyConfirm">
      <h4>Private applications</h4>
      <p>
        Assigned to you · Last 90 days. Sign in with your authenticator within
        five minutes of saving a change.
      </p>
      <div className="inline">
        <Button disabled={busy} onClick={() => load()}>
          {items ? "Refresh applications" : "Review applications"}
        </Button>
        {items && (
          <Button
            disabled={busy}
            onClick={() => {
              setReport(undefined);
              setItems(undefined);
              setNext(undefined);
              setNotice("");
            }}
          >
            Hide applications
          </Button>
        )}
      </div>
      {!withdrawn && items?.some((row) => row.review?.schedule?.overdue) && (
        <p role="status">
          HR follow-up needed. An invitation on this page has had no reply for
          48 hours.
        </p>
      )}
      {!withdrawn &&
        items?.some((row) => row.review?.schedule?.state === "proposed") && (
          <p role="status">
            Interview times need your confirmation on this page.
          </p>
        )}
      {items?.length === 0 && <p>No applications to review.</p>}
      {items?.map((item) => (
        <div className="policyItem" key={item.id}>
          <h4 dir="auto">{item.name}</h4>
          <p>
            {item.email} · {new Date(item.submitted_at).toLocaleString()}
          </p>
          {item.note && (
            <p dir="auto" className="reportBody">
              {item.note}
            </p>
          )}
          {item.has_cv && (
            <div className="inline">
              <Button
                disabled={busy}
                className="draftAction"
                aria-expanded={report?.id === item.id}
                onClick={() =>
                  report?.id === item.id
                    ? setReport(undefined)
                    : load(item.id, undefined, true)
                }
              >
                {reading === item.id
                  ? "Reading CV…"
                  : report?.id === item.id
                    ? "Hide evidence"
                    : "Find CV evidence"}
              </Button>
              <Button disabled={busy} onClick={() => load(item.id)}>
                Download CV
              </Button>
            </div>
          )}
          {report?.id === item.id && <EvidenceReview report={report.data} />}
          <Interview
            key={`${item.review?.version ?? 0}-${item.review?.deliveries.length ?? 0}`}
            email={item.email}
            name={item.name}
            title={title}
            review={item.review}
            busy={busy}
            withdrawn={withdrawn}
            save={(change) => save(item, change)}
          />
        </div>
      ))}
      {next && (
        <Button disabled={busy} onClick={() => load(undefined, next)}>
          Next applications
        </Button>
      )}
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
