import { useState } from "react";
import { Download, Printer, ShieldCheck } from "lucide-react";

export function RecoveryKit({
  codes,
  done,
}: {
  codes: string[];
  done: () => void;
}) {
  const [visible, show] = useState(false);
  const [saved, confirmSaved] = useState(false);
  const [accessed, setAccessed] = useState(false);
  function download() {
    const file = new Blob(
      [
        "EaseHive HR recovery codes\nKeep private. Each code works once for authenticator recovery.\n\n",
        codes.join("\n"),
        "\n",
      ],
      { type: "text/plain;charset=utf-8" },
    );
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    link.download = "EaseHiveHR-recovery-codes.txt";
    link.click();
    setAccessed(true);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <div className="kit">
      <p>
        <ShieldCheck size={18} /> Your authenticator is ready. Save these ten
        one-use codes in case you lose your phone. Keep them separate from your
        password.
      </p>
      <div className="kitPanel">
        <button type="button" className="primary" onClick={download}>
          <Download size={18} /> Download recovery codes
        </button>
        <p>
          The file is plain text. Move it to a password manager and delete the
          copy in Downloads.
        </p>
        <button
          type="button"
          className="back"
          aria-expanded={visible}
          onClick={() => {
            show(!visible);
            setAccessed(true);
          }}
        >
          {visible ? "Hide codes" : "View codes"}
        </button>
        {visible && (
          <>
            <div className="codes">
              {codes.map((code, i) => (
                <code key={i}>{code}</code>
              ))}
            </div>
            <button
              className="back"
              type="button"
              onClick={() => window.print()}
            >
              <Printer size={16} />
              Print codes
            </button>
          </>
        )}
      </div>
      <label>
        <input
          type="checkbox"
          checked={saved}
          disabled={!accessed}
          onChange={(e) => confirmSaved(e.target.checked)}
        />
        I’ve stored my codes somewhere safe
      </label>
      <button
        type="button"
        className="primary"
        disabled={!saved}
        onClick={done}
      >
        Continue
      </button>
    </div>
  );
}
