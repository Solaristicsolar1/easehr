import { useState } from "react";
import { companyRequest } from "./company";
import { AccessError } from "./account";
import { Button } from "./ui";

type Applicant = {
  id: string;
  name: string;
  email: string;
  note: string;
  submitted_at: string;
  has_cv: boolean;
};

export function Applicants({
  org,
  listing,
  session,
  lock,
}: {
  org: string;
  listing: string;
  session: string;
  lock: () => void;
}) {
  const [items, setItems] = useState<Applicant[]>();
  const [next, setNext] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function load(application?: string, after?: string) {
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "applications", {
        organisation_id: org,
        listing_id: listing,
        ...(application
          ? { action: "download", application_id: application }
          : { action: "list", after }),
      });
      if (application) {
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
          "Unable to open applications. Check your passkey session, permissions and file scanner.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="Private applications" className="policyConfirm">
      <h4>Private applications</h4>
      <p>Assigned to you · Last 90 days</p>
      <div className="inline">
        <Button disabled={busy} onClick={() => load()}>
          {items ? "Refresh applications" : "Review applications"}
        </Button>
        {items && (
          <Button
            disabled={busy}
            onClick={() => {
              setItems(undefined);
              setNext(undefined);
              setNotice("");
            }}
          >
            Hide applications
          </Button>
        )}
      </div>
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
            <Button disabled={busy} onClick={() => load(item.id)}>
              Download CV
            </Button>
          )}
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
