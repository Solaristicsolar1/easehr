import { useState, useEffect } from "react";
import { ShieldCheck, Plus } from "lucide-react";
import {
  companyRequest,
  type Company,
  type Member,
  type Position,
} from "./company";
import { Button } from "./ui";
import { AccessError } from "./account";
import { VacancyDraft } from "./vacancy-draft";

const actions = {
  "people.count": "View active headcount",
  "positions.read": "View job titles and departments",
  "positions.create": "Create job positions",
  "vacancy.draft": "Generate AI vacancy previews",
};
type Right = keyof typeof actions;
type Policy = {
  department: string | null;
  site: string | null;
  review: boolean;
  id: string;
  name: string;
  rights: Right[];
  members: string[];
};
type Access = {
  policies?: Policy[];
  grants?: Omit<Policy, "members">[];
  departments?: string[];
  sites?: { code: string; name: string }[];
  ai_enabled?: boolean;
  queued?: boolean;
  requests?: {
    id: string;
    member: string;
    department: string;
    title: string;
  }[];
  rights: Right[];
  positions?: Position[];
  people?: number;
};

export function Permissions({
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
  const [data, setData] = useState<Access>();
  const [busy, setBusy] = useState(true);
  const [message, setMessage] = useState("");
  const [scope, setScope] = useState("company");
  const [create, setCreate] = useState(false);
  const [open, setOpen] = useState(false);
  async function request(
    action: string,
    fields: object = {},
    success = "",
    signal?: AbortSignal,
  ) {
    setBusy(true);
    setMessage("");
    try {
      const reply = await companyRequest(
        session,
        "permissions",
        { organisation_id: company.id, action, ...fields },
        signal,
      );
      const result: Access = await reply.json();
      if (signal?.aborted) return;
      if (
        !Array.isArray(result.rights) ||
        (owner && !Array.isArray(result.policies))
      )
        throw new Error();
      setData(result);
      setMessage(
        result.queued ? "Sent to the Root Owner for approval." : success,
      );
      setOpen(false);
    } catch (error) {
      if (signal?.aborted) return;
      if (error instanceof AccessError && error.status === 401) {
        lock();
        return;
      }
      setData(undefined);
      setMessage(
        "Couldn’t confirm access. Check for duplicate names or changes, then sign in again if five minutes have passed.",
      );
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    void request("view", {}, "", controller.signal);
    return () => controller.abort();
  }, [company.id, session]);
  if (!owner && !data?.rights.length && !message) return null;
  const creators =
    data?.grants?.filter((g) => g.rights.includes("positions.create")) ?? [];
  const departments = [...new Set(creators.map((g) => g.department))];
  return (
    <section
      className="surface orgPanel permissionPanel"
      aria-label={owner ? "Company permissions" : "Assigned tasks"}
    >
      <div className="split">
        <h2>{owner ? "Access policies" : "Assigned tasks"}</h2>
        <ShieldCheck size={20} />
      </div>
      {owner && (
        <p>
          Give people specific tasks without changing their company role.
          Removing a policy leaves their existing role and other policies in
          place. If two policies cover the same department, direct creation
          takes priority over a request for approval.
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {!data && !busy && (
        <Button onClick={() => request("view")}>Reload permissions</Button>
      )}
      {busy && <p role="status">Checking permissions…</p>}
      <fieldset disabled={busy}>
        {data?.grants?.map((g) => (
          <div key={g.id}>
            <strong>
              {g.name} · {g.department || g.site || "Whole company"}
            </strong>
            <p>
              {g.rights.map((r) => actions[r]).join(", ")}
              {g.review ? " · Owner approval required for new positions" : ""}
            </p>
          </div>
        ))}
        {data?.policies && (
          <>
            <div className="split">
              <div>
                <h3>AI vacancy previews</h3>
                <p>
                  {data.ai_enabled
                    ? "Allowed for authorised people"
                    : "Paused for everyone"}
                </p>
              </div>
              <Button
                onClick={() =>
                  void request(
                    data.ai_enabled ? "pause" : "resume",
                    {},
                    "AI setting updated.",
                  )
                }
              >
                {data.ai_enabled ? "Pause previews" : "Resume previews"}
              </Button>
            </div>
            {!!data.requests?.length && (
              <div>
                <h3>Position requests</h3>
                {data.requests.map((q) => (
                  <article key={q.id}>
                    <strong>
                      {q.title} · {q.department}
                    </strong>
                    <span>
                      Requested by{" "}
                      {members.find((m) => m.id === q.member)?.name ?? q.member}{" "}
                      · {q.member.slice(0, 8)}
                    </span>
                    <div className="split">
                      <Button
                        onClick={() =>
                          void request(
                            "reject",
                            { ticket: q.id },
                            "Request rejected.",
                          )
                        }
                      >
                        Reject request
                      </Button>
                      <Button
                        className="solid"
                        onClick={() =>
                          void request(
                            "approve",
                            { ticket: q.id },
                            "Position approved and created.",
                          )
                        }
                      >
                        Approve position
                      </Button>
                    </div>
                  </article>
                ))}
              </div>
            )}
            <Button onClick={() => void request("view")}>
              Refresh requests
            </Button>
          </>
        )}
        {data?.policies && (
          <>
            <div className="split">
              <strong>
                {data.policies.length}{" "}
                {data.policies.length === 1 ? "policy" : "policies"}
              </strong>
              <Button
                className="solid"
                onClick={() => {
                  setOpen(!open);
                  setScope("company");
                  setCreate(false);
                }}
              >
                {open ? (
                  "Cancel"
                ) : (
                  <>
                    <Plus size={16} />
                    Create policy
                  </>
                )}
              </Button>
            </div>
            {open && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = new FormData(e.currentTarget);
                  if (!form.getAll("rights").length) {
                    setMessage("Choose at least one permission.");
                    return;
                  }
                  void request(
                    "create",
                    {
                      name: form.get("name"),
                      rights: form.getAll("rights"),
                      department: form.get("department"),
                      site: form.get("site"),
                      review: form.has("review"),
                    },
                    "Policy created. Assign it to a person below.",
                  );
                }}
              >
                <label>
                  Policy name
                  <input
                    required
                    maxLength={60}
                    name="name"
                    placeholder="Hiring coordinator"
                  />
                </label>
                <label>
                  Scope
                  <select
                    value={scope}
                    onChange={(e) => {
                      setScope(e.target.value);
                      setCreate(false);
                    }}
                  >
                    <option value="company">Whole company</option>
                    <option value="department">One department</option>
                    <option value="site">One work site</option>
                  </select>
                </label>
                {scope === "department" && (
                  <label>
                    Department
                    <select required name="department" defaultValue="">
                      <option value="" disabled>
                        Choose an existing department
                      </option>
                      {data.departments?.map((d) => (
                        <option key={d}>{d}</option>
                      ))}
                    </select>
                    Departments come from active positions in Onboarding.
                  </label>
                )}
                {scope === "site" && (
                  <label>
                    Work site
                    <select required name="site" defaultValue="">
                      <option value="" disabled>
                        Choose an active site
                      </option>
                      {data.sites?.map((s) => (
                        <option value={s.code} key={s.code}>
                          {s.name} · {s.code}
                        </option>
                      ))}
                    </select>
                    Counts current primary site assignments only. Set up sites
                    in Attendance.
                  </label>
                )}
                {Object.entries(actions)
                  .filter(
                    ([id]) =>
                      scope === "company" ||
                      (scope === "department"
                        ? id !== "vacancy.draft"
                        : id === "people.count"),
                  )
                  .map(([id, label]) => (
                    <label key={scope + id} className="permissionChoice">
                      <input
                        type="checkbox"
                        name="rights"
                        value={id}
                        onChange={(e) => {
                          if (id === "positions.create")
                            setCreate(e.target.checked);
                        }}
                      />
                      {label}
                    </label>
                  ))}
                {create && (
                  <label className="permissionChoice">
                    <input type="checkbox" name="review" defaultChecked />
                    Require owner approval for new positions
                  </label>
                )}
                {scope === "company" && (
                  <p>
                    AI previews can send a fictional job brief to the configured
                    provider. They cannot publish jobs or open applications.
                  </p>
                )}
                <Button className="solid" type="submit">
                  Save policy
                </Button>
              </form>
            )}
            {!open && !data.policies.length && (
              <p>
                No custom access yet. For example, give a hiring coordinator
                permission to draft a vacancy without access to candidate files.
              </p>
            )}
            {data.policies.map((p) => (
              <article key={p.id}>
                <h3>{p.name}</h3>
                <p>
                  {p.department
                    ? "Department · " + p.department
                    : p.site
                      ? "Site · " + p.site
                      : "Whole company"}
                  {p.rights.includes("positions.create") &&
                    (p.review
                      ? " · Owner approval required"
                      : " · Direct creation")}
                </p>
                <ul>
                  {p.rights.map((r) => (
                    <li key={r}>{actions[r]}</li>
                  ))}
                </ul>
                {p.members.map((id) => (
                  <div key={id} className="split">
                    <span>{members.find((m) => m.id === id)?.name ?? id}</span>
                    <Button
                      onClick={() =>
                        request(
                          "revoke",
                          { policy: p.id, member: id },
                          "Assignment removed.",
                        )
                      }
                    >
                      Revoke
                    </Button>
                  </div>
                ))}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void request(
                      "assign",
                      {
                        policy: p.id,
                        member: new FormData(e.currentTarget).get("member"),
                      },
                      "Policy assigned.",
                    );
                  }}
                >
                  <label>
                    Assign {p.name} to
                    <select name="member" defaultValue="" required>
                      <option value="" disabled>
                        Choose a person
                      </option>
                      {members
                        .filter(
                          (m) =>
                            m.role !== "root_owner" &&
                            !p.members.includes(m.id),
                        )
                        .map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name} · {m.role} · {m.id.slice(0, 8)}
                          </option>
                        ))}
                    </select>
                  </label>
                  <div className="split">
                    <Button type="submit">Assign policy</Button>
                    <Button
                      onClick={() => {
                        if (
                          window.confirm(
                            "Delete this policy and remove all its assignments?",
                          )
                        )
                          void request(
                            "delete",
                            { policy: p.id },
                            "Policy deleted.",
                          );
                      }}
                    >
                      Delete policy
                    </Button>
                  </div>
                </form>
              </article>
            ))}
          </>
        )}
        {data?.people !== undefined && <p>Active people · {data.people}</p>}
        {data?.positions && (
          <>
            <h3>Job positions</h3>
            {data.positions.map((p) => (
              <p key={JSON.stringify(p)}>
                {p.title} · {p.department}
              </p>
            ))}
          </>
        )}
        {data?.rights.includes("positions.create") && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              void request(
                "position",
                {
                  department: form.get("department"),
                  title: form.get("title"),
                },
                "Position created.",
              );
              e.currentTarget.reset();
            }}
          >
            <label>
              Department
              {departments.includes(null) ? (
                <input required name="department" maxLength={80} />
              ) : (
                <select required name="department">
                  {departments.map((d) => d && <option key={d}>{d}</option>)}
                </select>
              )}
            </label>
            <label>
              Job title
              <input required name="title" maxLength={100} />
            </label>
            <Button type="submit">Submit position</Button>
          </form>
        )}
        {data?.rights.includes("vacancy.draft") &&
          company.role !== "hr" &&
          (data.ai_enabled ? (
            <VacancyDraft
              company={company}
              session={session}
              lock={lock}
              previewOnly
            />
          ) : (
            <p>AI vacancy previews are paused.</p>
          ))}
      </fieldset>
    </section>
  );
}
