import { useState } from "react";
import { AccessError } from "./account";
import { companyRequest } from "./company";
import { Button } from "./ui";

type Citation = { file_id: string; start: number; end: number };
type Hit = {
  title: string;
  version: number;
  quote: string;
  citation: Citation;
  first_line: number;
  last_line: number;
};
type Source = Hit & { before: string; after: string };

function Reference({ hit }: { hit: Hit }) {
  return (
    <>
      <h3 dir="auto">{hit.title}</h3>
      <p className="policyMeta">
        Version {hit.version} ·{" "}
        {hit.first_line === hit.last_line
          ? "Line " + hit.first_line
          : "Lines " + hit.first_line + "–" + hit.last_line}{" "}
        · Characters {hit.citation.start + 1}–{hit.citation.end}
      </p>
    </>
  );
}

export function PolicySearch({
  semanticAvailable,
  org,
  session,
  lock,
  close,
}: {
  semanticAvailable: boolean;
  org: string;
  session: string;
  lock: () => void;
  close: () => void;
}) {
  const [semantic, setSemantic] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Hit[]>();
  const [source, setSource] = useState<Source>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function run(citation?: Citation) {
    setBusy(true);
    setSource(undefined);
    setResults(undefined);
    setNotice("");
    try {
      const response = await companyRequest(session, "policies", {
        organisation_id: org,
        ...(citation
          ? { action: "source", ...citation }
          : { action: "search", query: query.trim(), semantic }),
      });
      const data = await response.json();
      if (citation) setSource(data);
      else {
        setResults(data.matches);
        setNotice(
          data.matches.length === 0
            ? "No matching passages. Try a different policy keyword."
            : data.matches.length === 1
              ? "1 matching passage"
              : "Showing " + data.matches.length + " matches",
        );
      }
    } catch (error) {
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          "Search or source unavailable. Refresh the library to check access and current versions. Sign in again if your passkey session is over five minutes old.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <fieldset disabled={busy} aria-busy={busy}>
      <button type="button" className="link" onClick={close}>
        Back to library
      </button>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <label>
          {semantic ? "Policy question" : "Policy keywords"}
          <input
            type="search"
            value={query}
            required
            maxLength={160}
            autoComplete="off"
            placeholder={
              semantic
                ? "How many vacation days can I take?"
                : "e.g. annual leave"
            }
            onChange={(e) => {
              setQuery(e.target.value);
              setSource(undefined);
              setResults(undefined);
              setNotice("");
            }}
          />
        </label>
        {semanticAvailable && (
          <label className="fileChoice">
            <input
              type="checkbox"
              checked={semantic}
              onChange={(event) => {
                setSemantic(event.target.checked);
                setSource(undefined);
                setResults(undefined);
                setNotice("");
              }}
            />
            Search by meaning
          </label>
        )}
        <p>
          {semantic
            ? "Find related English passages using a local model. Check the source before relying on a match."
            : "Search current policies that apply to you. Up to five passages can match any of your words."}{" "}
          Leave out personal details.
        </p>
        <Button
          type="submit"
          className="solid"
          disabled={!/[\p{L}\p{N}]/u.test(query)}
        >
          Find passages
        </Button>
      </form>
      <p role="status">{busy ? "Checking current policies…" : notice}</p>
      {source && (
        <article className="policyItem">
          <Reference hit={source} />
          <p className="reportBody" dir="auto">
            {source.before}
            <mark>{source.quote}</mark>
            {source.after}
          </p>
          <Button onClick={() => run()}>Back to results</Button>
        </article>
      )}
      {results?.map((hit) => (
        <article
          className="policyItem"
          key={hit.citation.file_id + "-" + hit.citation.start}
        >
          <Reference hit={hit} />
          <p className="reportBody" dir="auto">
            {hit.quote}
          </p>
          <Button onClick={() => run(hit.citation)}>Open source</Button>
        </article>
      ))}
    </fieldset>
  );
}
