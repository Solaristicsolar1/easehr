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
type Policy = { id: string; name: string; rights: Right[]; members: string[] };
type Access = {
  policies?: Policy[];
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
      setMessage(success);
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
          place.
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {!data && !busy && (
        <Button onClick={() => request("view")}>Reload permissions</Button>
      )}
      {busy && <p role="status">Checking permissions…</p>}
      <fieldset disabled={busy}>
        {data?.policies && (
          <>
            <div className="split">
              <strong>
                {data.policies.length}{" "}
                {data.policies.length === 1 ? "policy" : "policies"}
              </strong>
              <Button className="solid" onClick={() => setOpen(!open)}>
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
                    { name: form.get("name"), rights: form.getAll("rights") },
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
                {Object.entries(actions).map(([id, label]) => (
                  <label key={id} className="permissionChoice">
                    <input type="checkbox" name="rights" value={id} />
                    {label}
                  </label>
                ))}
                <p>
                  AI previews can send a fictional job brief to the configured
                  provider. They cannot publish jobs or open applications.
                </p>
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
              <input required name="department" maxLength={60} />
            </label>
            <label>
              Job title
              <input required name="title" maxLength={60} />
            </label>
            <Button type="submit">Create position</Button>
          </form>
        )}
        {data?.rights.includes("vacancy.draft") && company.role !== "hr" && (
          <VacancyDraft
            company={company}
            session={session}
            lock={lock}
            previewOnly
          />
        )}
      </fieldset>
    </section>
  );
}
