import { Button } from "./ui";
import {
  companyPost,
  downloadDocument,
  type Company,
  type Member,
  type DocumentList,
} from "./company";

const labels = {
  letter: "Letter",
  certificate: "Certificate",
  contract: "Contract",
};
const maxBytes = 2 * 1024 * 1024;
function futureDate(days: number) {
  return new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
}
export function WorkerDocuments({
  company,
  member,
  data,
  session,
  run,
  refresh,
  back,
}: {
  company: Company;
  member: Member;
  data: DocumentList;
  session: string;
  run: (task: () => Promise<void>) => Promise<void>;
  refresh: (note: string) => Promise<void>;
  back: () => void;
}) {
  const scope = { organisation_id: company.id, member_id: member.id };
  return (
    <section className="surface orgPanel">
      <button className="link" onClick={back}>
        Company overview
      </button>
      <h2>{member.name} · Private documents</h2>
      {!data.files.length && <p>No active documents.</p>}
      {data.files.map((file) => (
        <div key={file.id} className="orgEntry">
          <div>
            <b>
              {labels[file.category]} · {file.id.slice(0, 8)}
            </b>
            <small>Expires {file.expires_on} at 00:00 UTC</small>
            <div className="inline">
              <Button
                onClick={() =>
                  void run(async () => {
                    const blob = await downloadDocument(session, {
                      ...scope,
                      document_id: file.id,
                    });
                    const url = URL.createObjectURL(blob);
                    const link = document.createElement("a");
                    link.href = url;
                    link.download = file.category + "-" + file.id + ".pdf";
                    link.click();
                    setTimeout(() => URL.revokeObjectURL(url), 30000);
                  })
                }
              >
                Download
              </Button>
              {data.manage && (
                <Button
                  onClick={() =>
                    void run(async () => {
                      if (
                        !window.confirm(
                          "Withdraw " +
                            labels[file.category] +
                            " " +
                            file.id.slice(0, 8) +
                            " from " +
                            member.name +
                            " at " +
                            company.name +
                            "? Previously downloaded copies remain available.",
                        )
                      )
                        return;
                      await companyPost(session, "document-revoke", {
                        ...scope,
                        document_id: file.id,
                      });
                      await refresh("Document withdrawn.");
                    })
                  }
                >
                  Withdraw
                </Button>
              )}
            </div>
          </div>
        </div>
      ))}
      {data.manage && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const values = new FormData(event.currentTarget);
            const file = values.get("pdf");
            if (!(file instanceof File) || !file.size || file.size > maxBytes) {
              const input = event.currentTarget.elements.namedItem(
                "pdf",
              ) as HTMLInputElement;
              input.setCustomValidity("Choose a PDF up to 2 MiB.");
              input.reportValidity();
              return;
            }
            if (
              !window.confirm(
                "Share this " +
                  values.get("category") +
                  " with " +
                  member.name +
                  " (" +
                  member.id +
                  ") at " +
                  company.name +
                  "?",
              )
            )
              return;
            void run(async () => {
              const bytes = new Uint8Array(await file.arrayBuffer());
              let binary = "";
              for (let offset = 0; offset < bytes.length; offset += 16384)
                binary += String.fromCharCode(
                  ...bytes.subarray(offset, offset + 16384),
                );
              await companyPost(session, "document-upload", {
                ...scope,
                category: values.get("category"),
                expires_on: values.get("expiry"),
                content: btoa(binary),
              });
              await refresh("Document scanned and shared.");
            });
            event.currentTarget.reset();
          }}
        >
          <h3>Share a document</h3>
          <label>
            Document type
            <select name="category" required defaultValue="">
              <option value="" disabled>
                Choose type
              </option>
              {Object.entries(labels).map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <label>
            Expiry date
            <input
              name="expiry"
              type="date"
              required
              min={futureDate(1)}
              max={futureDate(365)}
            />
          </label>
          <label>
            PDF file (up to 2 MiB)
            <input
              name="pdf"
              type="file"
              accept=".pdf,application/pdf"
              required
              onChange={(e) => e.currentTarget.setCustomValidity("")}
            />
          </label>
          <Button className="solid" type="submit">
            Scan and share
          </Button>
        </form>
      )}
    </section>
  );
}
