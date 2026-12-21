import {
  useEffect,
  useState,
  useRef,
  type ReactNode,
  type ButtonHTMLAttributes,
} from "react";
import { Sun, Moon, X, Search } from "lucide-react";
export function Brand() {
  return (
    <div className="brand">
      <svg
        viewBox="0 0 36 36"
        width="36"
        height="36"
        fill="currentColor"
        aria-hidden="true"
      >
        <path d="M3 12C3 6 7 3 13 3h21c0 6-4 9-10 9zm0 11c0-6 4-9 10-9h15c0 6-4 9-10 9zm0 2h29c0 5-4 9-10 9H12c-5 0-9-4-9-9Z" />
      </svg>
      EaseHR
    </div>
  );
}
export function ThemeButton() {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    function sync() {
      setDark(
        document.documentElement.dataset.theme
          ? document.documentElement.dataset.theme === "dark"
          : media.matches,
      );
    }
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  return (
    <button
      className="theme"
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      onClick={() => {
        document.documentElement.dataset.theme = dark ? "light" : "dark";
        setDark(!dark);
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}
export function Button({
  className = "",
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type={type} className={"action " + className} {...props} />;
}
export function SearchBox({
  value,
  onChange,
}: {
  value: string;
  onChange: (s: string) => void;
}) {
  return (
    <label className="lookup">
      <Search size={16} />
      <input
        type="search"
        aria-label="Search people"
        placeholder="Search people"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
export function Modal({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      className="sheet"
      ref={ref}
      aria-labelledby="dialog-title"
      onCancel={close}
    >
      <div className="split">
        <h2 id="dialog-title">{title}</h2>
        <Button aria-label="Close" onClick={close}>
          <X size={18} />
        </Button>
      </div>
      {children}
    </dialog>
  );
}
export function DataTable({
  columns,
  children,
  caption,
}: {
  columns: string[];
  children: ReactNode;
  caption: string;
}) {
  return (
    <div className="tablewrap" role="region" aria-label={caption} tabIndex={0}>
      <table aria-label={caption}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
