export type Challenge = { ticket: string } & (
  | { stage: "create"; options: PublicKeyCredentialCreationOptionsJSON }
  | {
      stage: "authorize" | "prove";
      options: PublicKeyCredentialRequestOptionsJSON;
    }
);
export type Session = {
  id: string;
  current: boolean;
  method: string;
  browser: string;
  expires: string;
};
type SessionList = { sessions: Session[] };
type Finish =
  "key-confirm" | "keys/finish" | "login/finish" | "recovery/finish";
export type Setup = { ticket: string; key: string; qr: string[]; ttl: number };
type Result = {
  register: { requested: true };
  employee: { requested: true };
  "codes/replace": { backups: string[] };
  setup: Setup;
  "key-setup": Challenge;
  "key-confirm": Challenge | { created: true };
  complete: { user_id: string; backups: string[] };
  login: Challenge | { signed_in: true };
  "keys/start": Challenge;
  "login/finish": { signed_in: true };
  "keys/finish":
    | Challenge
    | { event: "passkey_added"; devices: { backupEligible: boolean }[] };
  "recovery/claim": Challenge;
  "recovery/finish": Challenge | { state: "complete" };
  "recovery/dispute": { state: "cancelled" | "disputed" };
  sessions: SessionList;
  logout: { signed_out: true };
  "logout-all": { signed_out: true };
};
export class AccessError extends Error {
  status: number;
  constructor(status: number) {
    super("Account request failed");
    this.status = status;
  }
}
function validResult(
  action: keyof Result,
  r: Record<string, unknown>,
): boolean {
  const challenge =
    typeof r.ticket === "string" &&
    /^[a-f0-9]{64}$/.test(r.ticket) &&
    !!r.options &&
    typeof r.options === "object" &&
    "challenge" in r.options;
  switch (action) {
    case "sessions":
      return (
        Array.isArray(r.sessions) &&
        r.sessions.every(
          (s) =>
            s &&
            typeof s.id === "string" &&
            typeof s.browser === "string" &&
            typeof s.current === "boolean" &&
            typeof s.method === "string" &&
            typeof s.expires === "string",
        )
      );
    case "logout":
    case "logout-all":
      return r.signed_out === true;
    case "employee":
    case "register":
      return r.requested === true;
    case "setup":
      return (
        typeof r.ticket === "string" &&
        /^[a-f0-9]{64}$/.test(r.ticket) &&
        typeof r.key === "string" &&
        /^[A-Z2-7]{32}$/.test(r.key) &&
        typeof r.ttl === "number" &&
        Number.isInteger(r.ttl) &&
        r.ttl > 0 &&
        r.ttl <= 600 &&
        Array.isArray(r.qr) &&
        r.qr.length >= 21 &&
        r.qr.length <= 177 &&
        r.qr.every(
          (row, _, rows) =>
            typeof row === "string" &&
            row.length === rows.length &&
            /^[01]+$/.test(row),
        )
      );
    case "complete":
    case "codes/replace":
      return (
        (action === "codes/replace" || typeof r.user_id === "string") &&
        Array.isArray(r.backups) &&
        r.backups.length === 10 &&
        r.backups.every(
          (x) => typeof x === "string" && /^[a-f0-9]{32}$/.test(x),
        )
      );
    case "login":
      return (challenge && r.stage === "authorize") || r.signed_in === true;
    case "login/finish":
      return r.signed_in === true;
    case "key-setup":
      return challenge && r.stage === "create";
    case "key-confirm":
      return (challenge && r.stage === "prove") || r.created === true;
    case "keys/start":
      return challenge && (r.stage === "create" || r.stage === "authorize");
    case "keys/finish":
      return (
        (r.event === "passkey_added" &&
          Array.isArray(r.devices) &&
          r.devices.length > 0 &&
          r.devices.every((d) => d && typeof d.backupEligible === "boolean")) ||
        (challenge && (r.stage === "create" || r.stage === "prove"))
      );
    case "recovery/dispute":
      return r.state === "cancelled" || r.state === "disputed";
    case "recovery/claim":
      return challenge && r.stage === "create";
    case "recovery/finish":
      return (
        r.state === "complete" ||
        (challenge && (r.stage === "create" || r.stage === "prove"))
      );
  }
}
export async function post<K extends keyof Result>(
  action: K,
  body: object = {},
): Promise<Result[K]> {
  const reply = await fetch("/api/v1/auth/" + action, {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    mode: "same-origin",
    cache: "no-store",
    redirect: "error",
    referrerPolicy: "no-referrer",
    signal: AbortSignal.timeout(20000),
  });
  if (!reply.ok) throw new AccessError(reply.status);
  const result = await reply.json();
  if (
    !result ||
    typeof result !== "object" ||
    Array.isArray(result) ||
    !validResult(action, result)
  )
    throw new AccessError(503);
  return result;
}
export async function prove(flow: Challenge, action: Finish) {
  const credential =
    flow.stage === "create"
      ? await navigator.credentials.create({
          publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(
            flow.options,
          ),
        })
      : await navigator.credentials.get({
          publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(
            flow.options,
          ),
        });
  if (!(credential instanceof PublicKeyCredential))
    throw new Error("Cancelled");
  return post(action, { ticket: flow.ticket, credential: credential.toJSON() });
}
