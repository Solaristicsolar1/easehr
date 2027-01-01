import { AccessError } from "./account";
export type Company = { id: string; name: string; role: string; scope: string };
export type RecordCheck = "passkeys" | "expired" | "recent";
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
  require_join_keys: boolean;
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
export type LeaveSummary = {
  role: "employee" | "manager" | "root_owner";
  policy_version: number | null;
  annual_available: number | null;
  requests: {
    employee: string;
    starts: string;
    ends: string;
    days: number;
    state: string;
  }[];
  limited: boolean;
};
export type AgreementHistory = {
  entries: {
    version: number;
    relationship: string;
    term: string;
    starts_on: string;
    ends_on: string | null;
  }[];
};
export type SharedDocument = {
  id: string;
  category: "letter" | "certificate" | "contract";
  expires_on: string;
};
export type DocumentList = { manage: boolean; files: SharedDocument[] };
export type ContractNotice = {
  name: string;
  member_id: string;
  version: number;
  ends_on: string;
  stage: "upcoming" | "overdue";
};
export type OwnerSummary = {
  people: number;
  invites: number;
  locations: number;
  positions: number;
  vacancies: number;
  added: boolean;
  roles: { department: string; title: string }[];
};
function ownerSummary(value: unknown): value is OwnerSummary {
  if (!value || typeof value !== "object") return false;
  const data = value as OwnerSummary;
  return (
    typeof data.added === "boolean" &&
    [
      data.people,
      data.invites,
      data.locations,
      data.positions,
      data.vacancies,
    ].every((n) => Number.isSafeInteger(n) && n >= 0) &&
    Array.isArray(data.roles) &&
    data.roles.length <= 10 &&
    data.roles.every((item) => fields(item, "department", "title"))
  );
}
type Result = {
  "add-position": OwnerSummary;
  "contract-queue": { items: ContractNotice[] };
  "document-list": DocumentList;
  "document-upload": { id: string };
  "document-revoke": { id: string };
  "agreement-history": AgreementHistory;
  "leave-summary": LeaveSummary;
  list: {
    companies: Company[];
    invited: boolean;
    can_register: boolean;
    personal_email: boolean;
  };
  directory: {
    owner: OwnerSummary | null;
    members: Member[];
    record_check: RecordCheck;
  };
  manage: Management;
  "join-policy": { required: boolean };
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
    case "contract-queue":
      return (
        Array.isArray(r.items) &&
        r.items.length <= 50 &&
        r.items.every(
          (item) =>
            fields(item, "name", "member_id", "ends_on") &&
            Number.isInteger(item.version) &&
            ["upcoming", "overdue"].includes(item.stage),
        )
      );
    case "agreement-history":
      return (
        Array.isArray(r.entries) &&
        r.entries.length <= 25 &&
        r.entries.every(
          (e) =>
            fields(e, "relationship", "term", "starts_on") &&
            Number.isInteger(e.version) &&
            (typeof e.ends_on === "string" || e.ends_on === null),
        )
      );
    case "document-list":
      return (
        typeof r.manage === "boolean" &&
        Array.isArray(r.files) &&
        r.files.every(
          (file) =>
            fields(file, "id", "category", "expires_on") &&
            ["letter", "certificate", "contract"].includes(file.category),
        )
      );
    case "document-upload":
    case "document-revoke":
      return fields(r, "id");
    case "list":
      return (
        typeof r.invited === "boolean" &&
        typeof r.can_register === "boolean" &&
        typeof r.personal_email === "boolean" &&
        Array.isArray(r.companies) &&
        r.companies.every((c) => fields(c, "id", "name", "scope", "role"))
      );
    case "leave-summary":
      return (
        typeof r.role === "string" &&
        ["employee", "manager", "root_owner"].includes(r.role) &&
        (r.policy_version === null || Number.isInteger(r.policy_version)) &&
        (r.annual_available === null || Number.isFinite(r.annual_available)) &&
        typeof r.limited === "boolean" &&
        Array.isArray(r.requests) &&
        r.requests.every(
          (entry) =>
            fields(entry, "employee", "starts", "ends", "state") &&
            Number.isInteger(entry.days),
        )
      );
    case "add-position":
      return ownerSummary(r);
    case "directory":
      return (
        (r.owner === null || ownerSummary(r.owner)) &&
        (r.record_check === "passkeys" ||
          r.record_check === "expired" ||
          r.record_check === "recent") &&
        Array.isArray(r.members) &&
        r.members.every(
          (m) =>
            fields(m, "id", "name") &&
            (m.role === undefined || typeof m.role === "string"),
        )
      );
    case "join-policy":
      return typeof r.required === "boolean";
    case "manage":
      return (
        typeof r.require_join_keys === "boolean" &&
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
  signal?: AbortSignal,
): Promise<Result[K]> {
  const response = await companyRequest(session, action, data, signal);
  const result = await response.json();
  if (!result || !valid(action, result)) throw new AccessError(503);
  return result;
}
export class CompanyAccessError extends AccessError {
  readonly action: string;
  constructor(status: number, action: string) {
    super(status);
    this.action = action;
  }
}
export async function companyRequest(
  session: string,
  action:
    | keyof Result
    | "document-download"
    | "agent-activity"
    | "cases"
    | "attendance"
    | "attendance-keys"
    | "applications"
    | "vacancies"
    | "vacancy-draft"
    | "file-access"
    | "policies"
    | "clock"
    | "site-access"
    | "geofences"
    | "team-calendar"
    | "schedules"
    | "partial-leave"
    | "duties"
    | "location-groups",
  data: object,
  signal?: AbortSignal,
) {
  const timeout = AbortSignal.timeout(
    action === "applications" ||
      action === "vacancy-draft" ||
      (action === "policies" &&
        (data as { action?: string }).action === "answer")
      ? 70000
      : 20000,
  );
  const response = await fetch("/api/v1/companies/" + action, {
    method: "POST",
    mode: "same-origin",
    credentials: "same-origin",
    redirect: "error",
    referrerPolicy: "no-referrer",
    cache: "no-store",
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: {
      "Content-Type": "application/json",
      "X-EaseHR-Session": session,
      ...(action === "vacancy-draft" ? { Accept: "application/x-ndjson" } : {}),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new CompanyAccessError(response.status, action);
  return response;
}
export async function downloadDocument(session: string, data: object) {
  const response = await companyRequest(session, "document-download", data);
  if (response.headers.get("content-type") !== "application/octet-stream")
    throw new AccessError(503);
  return response.blob();
}
