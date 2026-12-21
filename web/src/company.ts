import { AccessError } from "./account";
export type Company = { id: string; name: string; role: string; scope: string };
export type Member = { id: string; name: string; role?: string };
export type Position = { id: string; department: string; title: string };
export type Invitation = {
  id: string;
  email: string;
  display_name: string;
  role: string;
  position_id: string;
  manager_id: string | null;
  proposed_by: string | null;
  issuer: string;
  state: "requested" | "sent";
  expires_at: string;
};
export type Management = {
  role: "root_owner" | "security" | "hr";
  domain: string;
  positions: Position[];
  pending: Invitation[];
};
export type Preview = {
  company: string;
  domain: string;
  display_name: string;
  department: string;
  title: string;
  role: string;
};
type Result = {
  list: { companies: Company[] };
  directory: { members: Member[] };
  manage: Management;
  register: { sent: true };
  verify: {
    organisation_id: string;
    employee_number: string;
    role: "root_owner";
  };
  preview: Preview;
  accept: {
    organisation_id: string;
    employee_number: string;
    company: string;
    role: string;
  };
  position: { id: string };
  archive: { id: string };
  invite: { id: string };
  approve: { sent: true };
  cancel: { id: string };
};
function fields(value: unknown, ...keys: string[]) {
  return (
    !!value &&
    typeof value === "object" &&
    keys.every((k) => typeof (value as Record<string, unknown>)[k] === "string")
  );
}
function valid(action: keyof Result, r: Record<string, unknown>) {
  switch (action) {
    case "list":
      return (
        Array.isArray(r.companies) &&
        r.companies.every((c) => fields(c, "id", "name", "scope", "role"))
      );
    case "directory":
      return (
        Array.isArray(r.members) &&
        r.members.every(
          (m) =>
            fields(m, "id", "name") &&
            (m.role === undefined || typeof m.role === "string"),
        )
      );
    case "manage":
      return (
        typeof r.role === "string" &&
        ["root_owner", "security", "hr"].includes(r.role) &&
        typeof r.domain === "string" &&
        Array.isArray(r.positions) &&
        r.positions.every((p) => fields(p, "id", "department", "title")) &&
        Array.isArray(r.pending) &&
        r.pending.every(
          (i) =>
            fields(
              i,
              "id",
              "email",
              "display_name",
              "role",
              "position_id",
              "issuer",
              "expires_at",
            ) &&
            (i.manager_id === null || typeof i.manager_id === "string") &&
            (i.proposed_by === null || typeof i.proposed_by === "string") &&
            ["requested", "sent"].includes(i.state),
        )
      );
    case "register":
    case "approve":
      return r.sent === true;
    case "verify":
      return (
        fields(r, "organisation_id", "employee_number") &&
        r.role === "root_owner"
      );
    case "preview":
      return fields(
        r,
        "company",
        "domain",
        "display_name",
        "department",
        "title",
        "role",
      );
    case "accept":
      return fields(r, "company", "organisation_id", "role", "employee_number");
    case "position":
    case "archive":
    case "invite":
    case "cancel":
      return fields(r, "id");
  }
}
export async function companyPost<K extends keyof Result>(
  session: string,
  action: K,
  data: object = {},
): Promise<Result[K]> {
  const response = await fetch("/api/v1/companies/" + action, {
    method: "POST",
    mode: "same-origin",
    credentials: "same-origin",
    redirect: "error",
    referrerPolicy: "no-referrer",
    cache: "no-store",
    signal: AbortSignal.timeout(20000),
    headers: {
      "Content-Type": "application/json",
      "X-EaseHR-Session": session,
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new AccessError(response.status);
  const result = await response.json();
  if (!result || !valid(action, result)) throw new AccessError(503);
  return result;
}
