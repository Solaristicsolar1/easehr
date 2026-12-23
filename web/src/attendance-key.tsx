import { useState } from "react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

const states = {
  none: "No key registered",
  pending: "Waiting for HR",
  approved: "Approved",
  revoked: "Revoked",
  inactive: "Inactive",
};
type Entry = {
  state: keyof typeof states;
  version: number;
  reference: string | null;
  current_key: boolean;
  can_request: boolean;
};

export function AttendanceKey({
  company,
  member,
  session,
  lock,
}: {
  company: string;
  member: string;
  session: string;
  lock: () => void;
}) {
  const [entry, setEntry] = useState<Entry>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reference, setReference] = useState("");
  const [confirm, setConfirm] = useState(false);
  const hr = Boolean(member);
  async function send(action: "view" | "request" | "approve" | "revoke") {
    setBusy(true);
    setError("");
    setConfirm(false);
    try {
      const response = await companyRequest(session, "attendance-keys", {
        organisation_id: company,
        action,
        member_id: member || undefined,
        version: action === "view" ? undefined : entry?.version,
        reference: action === "approve" ? reference : undefined,
      });
      const row: Entry = await response.json();
      if (
        !Object.hasOwn(states, row.state) ||
        !Number.isInteger(row.version) ||
        typeof row.current_key !== "boolean" ||
        typeof row.can_request !== "boolean" ||
        (row.reference !== null &&
          (hr ||
            typeof row.reference !== "string" ||
            !/^[0-9a-f]{12}$/.test(row.reference)))
      )
        throw new Error();
      setEntry(row);
    } catch (e) {
      setEntry(undefined);
      if (e instanceof AccessError && e.status === 401) lock();
      else
        setError(
          "Could not confirm the key status. Sign in again and check the latest record.",
        );
    } finally {
      setBusy(false);
      setReference("");
    }
  }
  return (
    <details className="partialLeave">
      <summary>Attendance key</summary>
      <fieldset disabled={busy} aria-busy={busy}>
        <p>
          {hr
            ? "Check the employee’s identity in person or through a known contact before approving a key."
            : "This company can approve one device-bound passkey at a time. Use a spare key to report a loss, or contact HR."}
        </p>
        <Button onClick={() => send("view")}>
          {busy
            ? "Checking…"
            : entry
              ? "Refresh key status"
              : "Check key status"}
        </Button>
        {error && <p role="alert">{error}</p>}
        {entry && (
          <>
            <p role="status">
              Attendance key · <strong>{states[entry.state]}</strong>
            </p>
            {!hr && entry.state === "approved" && (
              <p>
                {entry.current_key
                  ? "You signed in with the approved key."
                  : "You signed in with a different key."}
              </p>
            )}
            {entry.can_request && !hr && (
              <Button className="solid" onClick={() => send("request")}>
                Request approval for this sign-in key
              </Button>
            )}
            {!hr &&
              !entry.can_request &&
              !["pending", "approved"].includes(entry.state) && (
                <p>
                  Check your work arrangement with HR. Register two device-bound
                  passkeys, then sign in with an eligible key and refresh.
                </p>
              )}
            {entry.reference && (
              <p>
                Show HR this reference within 15 minutes of requesting approval.{" "}
                <strong>{entry.reference}</strong>
              </p>
            )}
            {hr && entry.state === "pending" && (
              <>
                <label>
                  Employee’s 12-character reference
                  <input
                    autoComplete="off"
                    spellCheck={false}
                    maxLength={12}
                    value={reference}
                    onChange={(e) =>
                      setReference(e.target.value.trim().toLowerCase())
                    }
                  />
                </label>
                <Button
                  className="solid"
                  disabled={!/^[0-9a-f]{12}$/.test(reference)}
                  onClick={() => send("approve")}
                >
                  Approve attendance key
                </Button>
              </>
            )}
            {["pending", "approved", "inactive"].includes(entry.state) &&
              (confirm ? (
                <>
                  <p>
                    This permanently blocks this key for attendance here. For a
                    lost key, also remove it from the account.
                  </p>
                  <Button onClick={() => send("revoke")}>
                    Confirm revocation
                  </Button>
                  <Button onClick={() => setConfirm(false)}>Cancel</Button>
                </>
              ) : (
                <Button onClick={() => setConfirm(true)}>
                  Revoke attendance key
                </Button>
              ))}
          </>
        )}
      </fieldset>
    </details>
  );
}
