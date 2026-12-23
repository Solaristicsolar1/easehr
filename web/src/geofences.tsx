import { useState } from "react";
import { Radar } from "lucide-react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { simulate, type Settings, type Boundary } from "./geofence";
import { Button } from "./ui";

function Coordinates({ site }: { site?: Boundary }) {
  return (
    <>
      <label>
        Latitude
        <input
          type="number"
          name="latitude"
          step="any"
          min="-90"
          max="90"
          required
          defaultValue={site?.latitude}
        />
      </label>
      <label>
        Longitude
        <input
          type="number"
          name="longitude"
          step="any"
          min="-180"
          max="180"
          required
          defaultValue={site?.longitude}
        />
      </label>
    </>
  );
}

export function Geofences({
  company,
  session,
  lock,
}: {
  company: string;
  session: string;
  lock: () => void;
}) {
  const [data, setData] = useState<Settings>();
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("defaults");
  const [notice, setNotice] = useState("");
  const [code, setCode] = useState("");
  const [confirm, setConfirm] = useState(false);
  const selected = data?.selected;
  const current = data?.sites.find((s) => s.code === selected?.code);
  const companyMode = mode === "defaults";
  async function request(action: string, fields: object = {}) {
    setBusy(true);
    setNotice("");
    setConfirm(false);
    try {
      const reply = await companyRequest(session, "geofences", {
        organisation_id: company,
        action,
        version: action === "view" ? undefined : data?.version,
        ...fields,
      });
      const result = await reply.json();
      if (
        !Number.isInteger(result.version) ||
        typeof result.defaults?.enabled !== "boolean" ||
        !Array.isArray(result.sites)
      )
        throw new Error();
      setData(result);
      setCode(result.selected?.code ?? "");
      if (action !== "view")
        setNotice(
          action === "remove"
            ? "Boundary removed."
            : "Geofence settings saved.",
        );
    } catch (e) {
      setData(undefined);
      setMode("defaults");
      setCode("");
      if (e instanceof AccessError && e.status === 401) {
        lock();
        return;
      }
      setNotice(
        "Could not confirm settings. Check your access and site code, then reload.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="surface orgPanel">
      <div className="split">
        <h2>Geofencing</h2>
        <Radar size={20} />
      </div>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>Simulation only. Use fictional coordinates. No device tracking.</p>
        {!data ? (
          <Button onClick={() => request("view")}>
            Load geofence settings
          </Button>
        ) : (
          <>
            <p>
              <strong>
                {data.defaults.enabled ? "On for simulation" : "Off"}
              </strong>{" "}
              · {data.sites.length} configured sites
            </p>
            <label>
              Geofence task
              <select
                value={mode}
                onChange={(e) => {
                  setMode(e.target.value);
                  setNotice("");
                  setConfirm(false);
                  setCode("");
                  setData({ ...data, selected: null });
                }}
              >
                <option value="defaults">Company defaults</option>
                <option value="site">Site boundaries</option>
                <option value="test">Test a fictional point</option>
              </select>
            </label>
            {mode === "site" && (
              <>
                {data.sites.length > 0 && (
                  <details>
                    <summary>Configured sites</summary>
                    {data.sites.map((s) => (
                      <p key={s.code}>
                        {s.name} ({s.code}) · {s.radius ?? data.defaults.radius}{" "}
                        m radius · {s.accuracy ?? data.defaults.accuracy} m
                        accuracy
                      </p>
                    ))}
                  </details>
                )}
                <label>
                  Boundary site code
                  <input
                    value={code}
                    maxLength={32}
                    onChange={(e) => {
                      setCode(e.target.value.toUpperCase().trim());
                      setData({ ...data, selected: null });
                      setNotice("");
                      setConfirm(false);
                    }}
                  />
                </label>
                <Button
                  disabled={!/^[A-Z0-9][A-Z0-9_-]{0,31}$/.test(code)}
                  onClick={() => request("view", { site: code })}
                >
                  Load site boundary
                </Button>
              </>
            )}
            {(companyMode || selected) && (
              <form
                key={mode + data.version + code}
                onChange={() => {
                  setNotice("");
                  setConfirm(false);
                }}
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = new FormData(e.currentTarget);
                  const radius = Number(form.get("radius")) || null,
                    accuracy = Number(form.get("accuracy")) || null;
                  if (companyMode)
                    void request("defaults", {
                      radius,
                      accuracy,
                      enabled: form.get("enabled") === "yes",
                    });
                  else if (selected)
                    void request("boundary", {
                      site: selected.code,
                      site_version: selected.version,
                      latitude: Number(form.get("latitude")),
                      longitude: Number(form.get("longitude")),
                      radius,
                      accuracy,
                    });
                }}
              >
                {companyMode ? (
                  <>
                    <label>
                      Company geofencing
                      <select
                        name="enabled"
                        defaultValue={data.defaults.enabled ? "yes" : "no"}
                      >
                        <option value="no">Off</option>
                        <option value="yes">On for simulation</option>
                      </select>
                    </label>
                    <p>
                      Changing defaults updates every site that uses them.
                      Turning this off keeps saved boundaries.
                    </p>
                  </>
                ) : (
                  <>
                    <strong>
                      {selected?.name} · {selected?.code}
                    </strong>
                    <Coordinates site={current} />
                    <p>
                      Leave either limit blank to use the company default shown.
                    </p>
                  </>
                )}
                <label>
                  Radius in metres (10–5,000)
                  <input
                    type="number"
                    name="radius"
                    required={companyMode}
                    min={10}
                    max={5000}
                    defaultValue={
                      companyMode
                        ? data.defaults.radius
                        : (current?.radius ?? "")
                    }
                    placeholder={String(data.defaults.radius)}
                  />
                </label>
                <label>
                  Maximum GPS error in metres (1–250)
                  <input
                    type="number"
                    name="accuracy"
                    required={companyMode}
                    min={1}
                    max={250}
                    defaultValue={
                      companyMode
                        ? data.defaults.accuracy
                        : (current?.accuracy ?? "")
                    }
                    placeholder={String(data.defaults.accuracy)}
                  />
                </label>
                <Button type="submit" className="solid">
                  {companyMode ? "Save company defaults" : "Save site boundary"}
                </Button>
                {current &&
                  selected &&
                  (confirm ? (
                    <>
                      <Button
                        onClick={() =>
                          request("remove", {
                            site: selected.code,
                            site_version: selected.version,
                          })
                        }
                      >
                        Confirm removal of boundary
                      </Button>
                      <Button onClick={() => setConfirm(false)}>Cancel</Button>
                    </>
                  ) : (
                    <Button onClick={() => setConfirm(true)}>
                      Remove boundary
                    </Button>
                  ))}
              </form>
            )}
            {mode === "test" && (
              <form
                onChange={() => setNotice("")}
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = new FormData(e.currentTarget);
                  setNotice(
                    simulate(
                      data,
                      {
                        latitude: Number(form.get("latitude")),
                        longitude: Number(form.get("longitude")),
                      },
                      Number(form.get("error")),
                    ),
                  );
                }}
              >
                <p>
                  Test against loaded settings. The test point stays in this
                  browser.
                </p>
                <Coordinates />
                <label>
                  Reported GPS error in metres
                  <input
                    name="error"
                    type="number"
                    step="any"
                    min="0.01"
                    required
                  />
                </label>
                <Button type="submit" className="solid">
                  Test point
                </Button>
              </form>
            )}
            <Button onClick={() => request("view")}>
              Reload saved settings
            </Button>
          </>
        )}
      </fieldset>
      {(notice || busy) && (
        <p role="status">{busy ? "Checking settings…" : notice}</p>
      )}
    </section>
  );
}
