import { useState } from "react";
import { MapPinned } from "lucide-react";
import { companyRequest, type Company, type Member } from "./company";
import { AccessError } from "./account";
import { Button } from "./ui";

type Site = {
  site: string;
  name: string;
  until: string;
  version?: number;
  site_version?: number;
  epoch?: string;
};
type Check = Omit<Site, "until"> & { today: string };

export function SiteAccess({
  company,
  members,
  session,
  lock,
}: {
  company: Company;
  members: Member[];
  session: string;
  lock: () => void;
}) {
  const owner = company.role === "root_owner";
  const manager = company.role === "manager";
  const edit = owner || company.role === "hr";
  const [member, setMember] = useState("");
  const [rows, setRows] = useState<Site[]>();
  const [code, setCode] = useState("");
  const [until, setUntil] = useState("");
  const [checked, setChecked] = useState<Check>();
  const [remove, setRemove] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  function reset() {
    setChecked(undefined);
    setUntil("");
    setRemove("");
    setNotice("");
  }
  async function request(
    action: "list" | "check" | "grant" | "revoke",
    item?: Site | Check,
  ) {
    setBusy(true);
    setNotice("");
    try {
      const reply = await companyRequest(session, "site-access", {
        organisation_id: company.id,
        action,
        member_id: member || undefined,
        site: action === "check" ? code : item?.site,
        version: item?.version,
        site_version: item?.site_version,
        epoch: item?.epoch,
        until: action === "grant" ? until : undefined,
      });
      const data = await reply.json();
      if (action === "check") {
        if (
          data.site !== code ||
          typeof data.name !== "string" ||
          typeof data.today !== "string" ||
          !Number.isInteger(data.version) ||
          !Number.isInteger(data.site_version) ||
          typeof data.epoch !== "string"
        )
          throw new Error();
        setChecked(data);
        return;
      }
      if (
        !Array.isArray(data.sites) ||
        !data.sites.every(
          (row: Site) =>
            typeof row.site === "string" &&
            typeof row.name === "string" &&
            typeof row.until === "string",
        )
      )
        throw new Error();
      setRows(data.sites);
      reset();
      setCode("");
      if (action === "grant") setNotice("Site permission saved.");
      if (action === "revoke") setNotice("Site permission removed.");
    } catch (error) {
      reset();
      setRows(undefined);
      if (error instanceof AccessError && error.status === 401) {
        lock();
        return;
      }
      setNotice(
        "Could not confirm access. Check the person, site and dates, then reload permissions.",
      );
    } finally {
      setBusy(false);
    }
  }
  const choices = members.filter((m) =>
    owner ? m.role === "manager" : !m.role || m.role === "employee",
  );
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>Site permissions</h2>
        <MapPinned size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>
          {owner
            ? "Choose the sites a manager can review for direct reports."
            : manager
              ? "For a direct report, only sites you both have permission for appear."
              : edit
                ? "Assign one or more sites to an employee. Each permission expires separately."
                : "These permissions are separate from your primary work arrangement."}
        </p>
        {(edit || manager) && (
          <label>
            {owner
              ? "Branch manager"
              : manager
                ? "Review site access for"
                : "Employee for site access"}
            <select
              value={member}
              onChange={(e) => {
                setMember(e.target.value);
                reset();
                setCode("");
                setRows(undefined);
              }}
            >
              <option value="">
                {manager ? "My own sites" : "Choose a person"}
              </option>
              {choices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} · {m.id}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button disabled={edit && !member} onClick={() => request("list")}>
          {rows ? "Reload permissions" : "View site permissions"}
        </Button>
        {rows && (
          <>
            {rows.length === 0 ? (
              <p>
                No current {manager && member ? "shared " : ""}site permissions.
              </p>
            ) : (
              rows.map((row) => (
                <div className="job" key={row.site}>
                  <strong>
                    {row.name} · {row.site}
                  </strong>
                  <p>Through {row.until} UTC</p>
                  {edit &&
                    (remove === row.site ? (
                      <>
                        <Button onClick={() => request("revoke", row)}>
                          Confirm removal of {row.site}
                        </Button>
                        <Button onClick={() => setRemove("")}>
                          Cancel removal
                        </Button>
                      </>
                    ) : (
                      <Button
                        onClick={() => {
                          reset();
                          setRemove(row.site);
                        }}
                      >
                        Remove {row.site}
                      </Button>
                    ))}
                </div>
              ))
            )}
            {edit && !remove && (
              <>
                <label>
                  Permission site code
                  <input
                    maxLength={32}
                    value={code}
                    onChange={(e) => {
                      reset();
                      setCode(e.target.value.toUpperCase().trim());
                    }}
                  />
                </label>
                <Button
                  disabled={!/^[A-Z0-9][A-Z0-9_-]{0,31}$/.test(code)}
                  onClick={() => {
                    reset();
                    void request("check");
                  }}
                >
                  Verify site
                </Button>
                {checked && (
                  <>
                    <p>
                      {checked.name} · {checked.site}
                    </p>
                    <label>
                      Last day of access (UTC)
                      <input
                        type="date"
                        value={until}
                        min={checked.today}
                        max={new Date(
                          Date.parse(checked.today) + 364 * 86400000,
                        )
                          .toISOString()
                          .slice(0, 10)}
                        onChange={(e) =>
                          setUntil(
                            e.target.validity.valid ? e.target.value : "",
                          )
                        }
                      />
                    </label>
                    <p>
                      Starts immediately. Up to 365 days including today. Saving
                      replaces any existing expiry for this site.
                    </p>
                    <Button
                      className="solid"
                      disabled={!until}
                      onClick={() => request("grant", checked)}
                    >
                      Save permission for {checked.site}
                    </Button>
                  </>
                )}
              </>
            )}
          </>
        )}
      </fieldset>
      {(busy || notice) && (
        <p role="status">{busy ? "Checking permissions…" : notice}</p>
      )}
    </section>
  );
}
