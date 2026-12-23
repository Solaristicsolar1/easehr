import { useState } from "react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

const kinds = { onsite: "On site", remote: "Remote", duty: "Official duty" };
type Plan = {
  direction: "in" | "out";
  kind: keyof typeof kinds;
  fence: boolean;
  last: string | null;
};
const time = (value: string) =>
  new Date(value).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "medium",
    timeZone: "UTC",
  }) + " UTC";

export function WorkClock({
  company,
  session,
  lock,
}: {
  company: string;
  session: string;
  lock: () => void;
}) {
  const [events, setEvents] =
    useState<{ direction: "in" | "out"; at: string }[]>();
  const [plan, setPlan] = useState<Plan>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [point, setPoint] = useState({
    latitude: "",
    longitude: "",
    error: "",
  });
  const simulation = {
    latitude: Number(point.latitude),
    longitude: Number(point.longitude),
    error: Number(point.error),
  };
  const invalid =
    Object.values(point).some(
      (v) => !v.trim() || !Number.isFinite(Number(v)),
    ) ||
    Math.abs(simulation.latitude) > 90 ||
    Math.abs(simulation.longitude) > 180 ||
    simulation.error <= 0 ||
    simulation.error > 250;
  async function send(action: string, fields: object = {}) {
    const response = await companyRequest(session, "clock", {
      organisation_id: company,
      action,
      ...fields,
    });
    return response.json();
  }
  async function history() {
    setBusy(true);
    setNotice("");
    setEvents(undefined);
    try {
      const data = await send("history");
      if (
        !Array.isArray(data.events) ||
        !data.events.every(
          (item: { direction: string; at: string }) =>
            ["in", "out"].includes(item.direction) &&
            typeof item.at === "string",
        )
      )
        throw new Error();
      setEvents(data.events);
    } catch (e) {
      if (e instanceof AccessError && e.status === 401) lock();
      else setNotice("Sign in again to check recent records.");
    } finally {
      setBusy(false);
    }
  }
  async function check(confirm = false) {
    setEvents(undefined);
    setBusy(true);
    setNotice("");
    try {
      if (!confirm || !plan) {
        const data: Plan = await send("view");
        if (
          !["in", "out"].includes(data.direction) ||
          !Object.hasOwn(kinds, data.kind) ||
          typeof data.fence !== "boolean" ||
          (data.last !== null && typeof data.last !== "string")
        )
          throw new Error();
        setPlan(data);
        return;
      }
      const { direction } = plan;
      const start = await send("start", { direction });
      if (start.kind !== plan.kind || start.fence !== plan.fence)
        throw new Error();
      const proof = await navigator.credentials.get({
        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(
          start.options,
        ),
      });
      if (!(proof instanceof PublicKeyCredential)) throw new Error();
      const row = await send("finish", {
        direction,
        credential: proof.toJSON(),
        simulation: plan.fence ? simulation : undefined,
      });
      if (row.recorded !== direction || typeof row.last !== "string")
        throw new Error();
      setPlan(undefined);
      setNotice("Clocked " + direction + " at " + time(row.last) + ".");
    } catch (e) {
      setPlan(undefined);
      if (e instanceof AccessError && e.status === 401) lock();
      else
        setNotice(
          confirm
            ? "Could not confirm the result. Check recent records before retrying. If you need help, contact HR for a supervised record."
            : "Clock unavailable. Check your shift and approved key, then sign in again. Contact HR if you need a supervised record.",
        );
    } finally {
      setPoint({ latitude: "", longitude: "", error: "" });
      setBusy(false);
    }
  }
  return (
    <fieldset className="scheduleDay" disabled={busy} aria-busy={busy}>
      <h3>Work clock</h3>
      {plan ? (
        <>
          <p>
            {kinds[plan.kind]} ·{" "}
            {plan.direction === "in" ? "Ready to start" : "Clocked in"}
            {plan.last && (
              <>
                <br />
                Last {plan.direction === "in" ? "clock-out" : "clock-in"} ·{" "}
                {time(plan.last)}
              </>
            )}
          </p>
          {plan.fence && (
            <>
              <p>
                Use fictional coordinates for this practice site. Your full
                error range must fit inside one boundary. Never enter your
                actual location.
              </p>
              {(["latitude", "longitude", "error"] as const).map((field) => (
                <label key={field}>
                  {field === "error"
                    ? "Test accuracy in metres (up to 250)"
                    : "Test " + field}
                  <input
                    type="number"
                    step="any"
                    autoComplete="off"
                    value={point[field]}
                    onChange={(e) =>
                      setPoint({ ...point, [field]: e.target.value })
                    }
                  />
                </label>
              ))}
            </>
          )}
          <Button
            disabled={plan.fence && invalid}
            className="solid"
            onClick={() => check(true)}
          >
            Clock {plan.direction} with passkey
          </Button>
        </>
      ) : (
        <Button onClick={() => check()}>Check work clock</Button>
      )}
      <Button onClick={() => history()}>My recent clock records</Button>
      {events &&
        (events.length ? (
          <ol aria-label="Last ten clock records">
            {events.map((event) => (
              <li key={event.at}>
                Clock {event.direction} · {time(event.at)}
              </li>
            ))}
          </ol>
        ) : (
          <p>No clock records yet.</p>
        ))}
      {(busy || notice) && (
        <p role="status">{busy ? "Checking work clock…" : notice}</p>
      )}
    </fieldset>
  );
}
