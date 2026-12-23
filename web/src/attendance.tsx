import { WorkClock } from "./work-clock";
import { AttendanceKey } from "./attendance-key";
import { useState } from "react";
import { MapPin } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest, type Company, type Member } from "./company";
import { Button } from "./ui";

const modes = { off: "Off", optional: "Optional", required: "Required" };
const arrangements = {
  onsite: "On site",
  hybrid: "Hybrid",
  remote: "Remote",
  field: "Field work",
  exempt: "Exempt",
};
type Setup = {
  mode: keyof typeof modes;
  version: number;
  revision?: number;
  arrangement?: keyof typeof arrangements | null;
  site?: string | null;
  review?: boolean;
};
type Site = { name: string; code: string; version: number };

export function Attendance({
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
  const [setup, setSetup] = useState<Setup>();
  const [member, setMember] = useState("");
  const [choice, setChoice] = useState("");
  const [code, setCode] = useState("");
  const [site, setSite] = useState<Site>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const needsSite = choice === "onsite" || choice === "hybrid";
  function reset() {
    setSite(undefined);
    setCode("");
    setChoice("");
    setNotice("");
  }
  async function request(
    action: "view" | "policy" | "site" | "assign",
    fields: object = {},
  ) {
    setBusy(true);
    setNotice("");
    try {
      const response = await companyRequest(session, "attendance", {
        organisation_id: company.id,
        action,
        ...fields,
      });
      const data = await response.json();
      if (!Number.isInteger(data.version)) throw new Error();
      if (action === "site") {
        if (data.code !== code || typeof data.name !== "string")
          throw new Error();
        setSite(data);
        return;
      }
      if (
        !Object.hasOwn(modes, data.mode) ||
        (data.revision !== undefined &&
          (!Number.isInteger(data.revision) ||
            typeof data.review !== "boolean" ||
            (data.arrangement !== null &&
              !Object.hasOwn(arrangements, data.arrangement))))
      )
        throw new Error();
      reset();
      setSetup(data);
      if (action === "policy") setNotice("Company policy saved.");
      if (action === "assign") setNotice("Work arrangement saved.");
    } catch (error) {
      if (error instanceof AccessError && error.status === 401) {
        lock();
        return;
      }
      if (action === "site") {
        setSite(undefined);
        setNotice("Could not confirm this site. Check the code and try again.");
        return;
      }
      reset();
      setMember("");
      setSetup(undefined);
      setNotice(
        "Could not confirm the setup. Check access and reopen it before trying again.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>Attendance</h2>
        <MapPin size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>Practice records only. Live GPS tracking is off.</p>
        {!setup ? (
          <Button onClick={() => request("view")}>View attendance setup</Button>
        ) : (
          <>
            <p>
              Company policy · <strong>{modes[setup.mode]}</strong>
            </p>
            {company.role === "employee" &&
              setup.mode !== "off" &&
              setup.arrangement &&
              setup.arrangement !== "exempt" &&
              !setup.review && (
                <WorkClock company={company.id} session={session} lock={lock} />
              )}
            {company.role === "root_owner" && (
              <>
                <label>
                  New policy
                  <select
                    value={choice}
                    onChange={(e) => {
                      reset();
                      setChoice(e.target.value);
                    }}
                  >
                    <option value="">Choose a policy</option>
                    {Object.entries(modes)
                      .filter(([key]) => key !== setup.mode)
                      .map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                  </select>
                </label>
                {choice && (
                  <>
                    <p>
                      Changing the policy means HR must review existing
                      assignments before they can be used again.
                    </p>
                    <Button
                      className="solid"
                      onClick={() =>
                        request("policy", { version: setup.version, choice })
                      }
                    >
                      Set attendance to {choice}
                    </Button>
                  </>
                )}
              </>
            )}
            {company.role === "hr" && (
              <label>
                Employee record
                <select
                  value={member}
                  onChange={(e) => {
                    const id = e.target.value;
                    reset();
                    setMember(id);
                    if (id) void request("view", { member_id: id });
                    else setSetup({ mode: setup.mode, version: setup.version });
                  }}
                >
                  <option value="">Choose an employee</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} · {m.id}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {(company.role === "employee" ||
              (company.role === "hr" && member)) && (
              <AttendanceKey
                key={member + "-" + setup.version + "-" + setup.revision}
                member={member}
                session={session}
                company={company.id}
                lock={lock}
              />
            )}
            {setup.revision !== undefined && (
              <>
                <p>
                  {setup.arrangement ? (
                    <>
                      {setup.review ? "Previous" : "Current"} arrangement ·{" "}
                      <strong>{arrangements[setup.arrangement]}</strong>
                      {setup.site && " · " + setup.site}
                    </>
                  ) : (
                    "No arrangement assigned."
                  )}
                  {setup.review && " HR review needed."}
                </p>
                {company.role === "hr" && member && (
                  <>
                    <label>
                      Work arrangement
                      <select
                        value={choice}
                        onChange={(e) => {
                          reset();
                          setChoice(e.target.value);
                        }}
                      >
                        <option value="">Choose an arrangement</option>
                        {Object.entries(arrangements).map(([key, label]) => (
                          <option key={key} value={key}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                    {needsSite && (
                      <>
                        <label>
                          Primary site code
                          <input
                            value={code}
                            maxLength={32}
                            onChange={(e) => {
                              setCode(e.target.value.toUpperCase());
                              setSite(undefined);
                              setNotice("");
                            }}
                          />
                        </label>
                        {site ? (
                          <p>
                            Confirmed · {site.name} ({site.code})
                          </p>
                        ) : (
                          <Button
                            disabled={!code}
                            onClick={() => request("site", { site: code })}
                          >
                            Check site
                          </Button>
                        )}
                      </>
                    )}
                    {choice && (!needsSite || site) && (
                      <Button
                        className="solid"
                        onClick={() =>
                          request("assign", {
                            member_id: member,
                            version: setup.version,
                            revision: setup.revision,
                            choice,
                            site: site?.code,
                            site_version: site?.version,
                          })
                        }
                      >
                        Save arrangement
                      </Button>
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
      </fieldset>
      {(busy || notice) && (
        <p role="status">{busy ? "Checking attendance…" : notice}</p>
      )}
    </section>
  );
}
