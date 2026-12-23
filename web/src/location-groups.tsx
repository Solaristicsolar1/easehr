import { useState } from "react";
import { Layers } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

type Row = {
  code: string | null;
  name: string | null;
  version?: number;
  issue: string | null;
};
type Snapshot = { version: number; rows: Row[] };
const header = "code,name,kind,zone,parent_code";

export function LocationGroups({
  company,
  session,
  lock,
}: {
  company: string;
  session: string;
  lock: () => void;
}) {
  const [mode, setMode] = useState("group");
  const [group, setGroup] = useState("");
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [draft, setDraft] = useState("");
  const [preview, setPreview] = useState<Row[]>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const importing = mode === "import";
  const codes = draft.trim().split(/[\s,]+/);
  const removed = snapshot?.rows.filter((r) => !codes.includes(r.code!)) ?? [];
  const errors = preview?.filter((row) => row.issue).length;
  function edit(value: string) {
    setDraft(value);
    setPreview(undefined);
    setMessage("");
  }
  async function run(action: "open" | "preview" | "save" | "import") {
    setBusy(true);
    setMessage("");
    setPreview(undefined);
    try {
      const fields =
        action === "import"
          ? { csv_text: draft }
          : action === "open"
            ? { group }
            : {
                group,
                version: snapshot?.version,
                codes,
                versions:
                  action === "save"
                    ? preview?.map((row) => row.version)
                    : undefined,
              };
      const response = await companyRequest(session, "location-groups", {
        organisation_id: company,
        action,
        ...fields,
      });
      const data = await response.json();
      if (
        !Array.isArray(data.rows) ||
        !data.rows.every(
          (r: Row) =>
            r &&
            (typeof r.issue === "string" || r.issue === null) &&
            (typeof r.code === "string" || r.code === null) &&
            (typeof r.name === "string" || r.name === null),
        ) ||
        (!importing &&
          (!Number.isInteger(data.version) ||
            !data.rows.every(
              (r: Row) => r.issue || Number.isInteger(r.version),
            )))
      )
        throw new Error();
      if (action === "open" || action === "save") {
        setSnapshot(data);
        edit(data.rows.map((r: Row) => r.code).join("\n"));
        if (action === "save") setMessage("Group saved.");
      } else setPreview(data.rows);
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      if (e instanceof AccessError && [400, 413].includes(e.status))
        setMessage(
          importing
            ? "Check the CSV header, size and row count."
            : "Check site codes and the 500-site limit.",
        );
      else
        setMessage(
          importing
            ? "Could not check the CSV. Check access and try again."
            : "Could not confirm the group. Reopen it to check for changes.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>Company locations</h2>
        <Layers size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        <label>
          Location task
          <select
            value={mode}
            onChange={(e) => {
              setMode(e.target.value);
              setSnapshot(undefined);
              edit("");
            }}
          >
            <option value="group">Group existing sites</option>
            <option value="import">Check a location CSV</option>
          </select>
        </label>
        {importing ? (
          <>
            <p>
              Preview only. Paste up to 500 proposed locations with this header.
              Use an existing parent or leave it blank.
            </p>
            <code>{header}</code>
            <label>
              Location CSV
              <textarea
                rows={6}
                maxLength={50000}
                spellCheck={false}
                value={draft}
                onChange={(e) => edit(e.target.value)}
                placeholder={header + "\nIKJ,Ikeja,branch,Africa/Lagos,"}
              />
            </label>
            <Button disabled={!draft.trim()} onClick={() => run("import")}>
              Check CSV
            </Button>
          </>
        ) : (
          <>
            <label>
              Group code
              <input
                value={group}
                maxLength={32}
                placeholder="WEST"
                onChange={(e) => {
                  setGroup(e.target.value.toUpperCase().trim());
                  setSnapshot(undefined);
                  edit("");
                }}
              />
            </label>
            <Button
              disabled={!/^[A-Z0-9][A-Z0-9_-]{0,31}$/.test(group)}
              onClick={() => run("open")}
            >
              {snapshot ? "Reopen saved group" : "Open or start group"}
            </Button>
            {snapshot && (
              <>
                <p>
                  {snapshot.version
                    ? "Saved version " +
                      snapshot.version +
                      " · " +
                      snapshot.rows.length +
                      " sites"
                    : "New group"}{" "}
                  · {group}
                </p>
                <label>
                  Site codes
                  <textarea
                    rows={4}
                    spellCheck={false}
                    placeholder="IKJ, APA"
                    value={draft}
                    onChange={(e) => edit(e.target.value.toUpperCase())}
                  />
                </label>
                <p>
                  Enter up to 500 codes separated by commas or spaces. Preview
                  checks the current sites.
                </p>
                <Button disabled={!draft.trim()} onClick={() => run("preview")}>
                  Preview group
                </Button>
              </>
            )}
          </>
        )}
        {preview && (
          <>
            <p role="status">
              {preview.length} checked · {errors} with issues
              {importing ? " · No locations saved" : ""}
            </p>
            <ol
              className="siteResults"
              tabIndex={0}
              aria-label="Preview results"
              start={importing ? 2 : 1}
            >
              {preview.map((row, i) => (
                <li key={i}>
                  <strong>{row.code || "Invalid row"}</strong>
                  {row.name && " · " + row.name}
                  <br />
                  {row.issue || "Ready"}
                </li>
              ))}
            </ol>
            {!importing && removed.length > 0 && (
              <p>
                Removing from this group only ·{" "}
                {removed.map((r) => r.code).join(", ")}
              </p>
            )}
            {!importing && errors === 0 && (
              <Button className="solid" onClick={() => run("save")}>
                Save group {group}
              </Button>
            )}
          </>
        )}
      </fieldset>
      {(busy || message) && (
        <p role="status">{busy ? "Checking locations…" : message}</p>
      )}
    </section>
  );
}
