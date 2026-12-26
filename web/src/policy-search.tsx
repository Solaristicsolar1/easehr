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
  canAnswer,
  semanticAvailable,
  org,
  session,
  lock,
  close,
}: {
  canAnswer: boolean;
  semanticAvailable: boolean;
  org: string;
  session: string;
  lock: () => void;
  close: () => void;
}) {
  const [answer, setAnswer] = useState<string>();
  const [confirmed, setConfirmed] = useState(false);
  const [asking, setAsking] = useState(false);
  const [semantic, setSemantic] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Hit[]>();
  const [source, setSource] = useState<Source>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function ask() {
    if (!confirmed || !results?.length) return;
    setBusy(true);
    setAsking(true);
    setConfirmed(false);
    setNotice("");
    setResults(undefined);
    try {
      const response = await companyRequest(session, "policies", {
        organisation_id: org,
        action: "answer",
        query: query.trim(),
        semantic,
        fictional: true,
        citations: results.map((hit) => hit.citation),
      });
      const data = await response.json();
      if (data.status === "answered") {
        setAnswer(data.sentence);
        setResults(data.matches);
        setNotice("Source verified. Check the full policy for exceptions.");
      } else
        setNotice(
          data.status === "unavailable"
            ? "Gemini is unavailable. Try local search or ask HR."
            : "I couldn’t verify a direct answer. Ask HR to clarify the policy.",
        );
    } catch (error) {
      if (error instanceof AccessError && error.status === 401) lock();
      else
        setNotice(
          error instanceof AccessError && error.status === 429
            ? "AI request limit reached. Local search is still available."
            : "Answer unavailable. Check your access and search again before sharing any text.",
        );
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }
  async function run(citation?: Citation) {
    setConfirmed(false);
    setAnswer(undefined);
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
            ? "No matching passages. Try another keyword or ask HR for guidance."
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
              setConfirmed(false);
              setAnswer(undefined);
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
                setConfirmed(false);
                setAnswer(undefined);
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
      <p role="status">
        {asking
          ? "Checking your question against the passages…"
          : busy
            ? "Checking current policies…"
            : notice}
      </p>
      {answer && (
        <div className="policyAnswer">
          <strong>AI-selected policy answer</strong>
          <p dir="auto">“{answer}”</p>
          <p>
            This is a policy excerpt. Ask HR about your own balance or
            eligibility.
          </p>
        </div>
      )}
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
      {canAnswer && !answer && !!results?.length && (
        <div className="policyAnswer">
          <h3>Ask Gemini</h3>
          <p>
            Google will receive your question and all {results.length} passages
            shown above, including their titles. This can use paid quota. Google
            may retain the text. Use fictional examples only.
          </p>
          <label className="reportCheck fileChoice">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            I reviewed this fictional content and agree to send it to Gemini.
          </label>
          <Button
            className="solid draftAction"
            disabled={!confirmed}
            onClick={ask}
          >
            Get a cited answer
          </Button>
        </div>
      )}
    </fieldset>
  );
}
