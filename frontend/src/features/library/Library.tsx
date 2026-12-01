import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { ErrorText, Loading, useResource } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import { formatRoute, navigate } from "../../lib/route.ts";
import { highlight } from "../../lib/text.ts";
import type { IndexStatus, LibraryResult, PaperRow, TopicsResult } from "../../types/api.ts";

const SORT_LABELS: Record<string, string> = {
  relevance: "Relevance",
  matched: "Keywords matched, then first author",
  author: "First author (A–Z)",
  year: "Year (newest)",
  title: "Title (A–Z)",
  keyword: "Primary keyword (A–Z)",
};

function Highlighted({ text, terms }: { text: string; terms: string[] }) {
  return <>{highlight(text, terms).map((part, index) => part.hit ? <mark key={index}>{part.text}</mark> : part.text)}</>;
}

export function Library({ q, sort, topic, selected, onToggle, onCompare, onClear, onIndexed }: {
  q: string; sort: string; topic: number | null;
  selected: string[]; onToggle: (id: string) => void; onCompare: () => void; onClear: () => void;
  onIndexed: (status: IndexStatus) => void;
}) {
  const [draft, setDraft] = useState(q);
  const [showWeak, setShowWeak] = useState(false);
  const [upload, setUpload] = useState<{ busy: boolean; message: string }>({ busy: false, message: "" });
  const params = new URLSearchParams({ q, sort });
  if (topic !== null) params.set("topic", String(topic));
  const library = useResource<LibraryResult>(`/api/papers?${params}`);
  const topics = useResource<TopicsResult>("/api/topics");

  useEffect(() => setDraft(q), [q]);
  useEffect(() => setShowWeak(false), [q, sort, topic]);

  const status = library.data?.index;
  useEffect(() => {
    if (!status) return;
    onIndexed(status);
    if (status.state !== "indexing") return;
    const timer = setTimeout(() => { library.reload(); topics.reload(); }, 2500);
    return () => clearTimeout(timer);
  }, [status?.state, status?.done]);

  function search(event: FormEvent) {
    event.preventDefault();
    navigate({ view: "library", q: draft.trim(), sort, topic });
  }

  async function add(file: File) {
    setUpload({ busy: true, message: "" });
    try {
      const params = new URLSearchParams({ filename: file.name });
      await api(`/api/papers?${params}`, { method: "POST", body: file, headers: { "Content-Type": "application/pdf" } });
      setUpload({ busy: false, message: `Added “${file.name}”. Indexing it now.` });
      library.reload();
    } catch (reason) {
      setUpload({ busy: false, message: reason instanceof Error ? reason.message : "Upload failed." });
    }
  }

  const papers = library.data?.papers ?? [];
  const strong = papers.filter((paper) => !paper.weak);
  const weak = papers.filter((paper) => paper.weak);
  const visible = showWeak ? papers : strong;
  const query = library.data?.query;
  const terms = query?.terms ?? [];
  const topicName = useMemo(() => {
    const match = topics.data?.topics.find((item) => item.id === topic);
    return match ? match.terms.slice(0, 3).join(" · ") : null;
  }, [topics.data, topic]);

  return <div className="page">
    <header className="page-head">
      <div>
        <h1>Library</h1>
        <p className="sub">{status ? `${status.total} papers on this computer` : " "}</p>
      </div>
      <label className="upload">
        <button type="button" className="primary" tabIndex={-1} disabled={upload.busy}>{upload.busy ? "Uploading…" : "Add PDF"}</button>
        <input type="file" accept="application/pdf,.pdf" disabled={upload.busy} aria-label="Add a PDF to the library"
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (file) void add(file);
          }} />
      </label>
    </header>
    {upload.message && <p className="note" role="status" style={{ marginTop: 12 }}>{upload.message}</p>}
    {status?.state === "indexing" && <div style={{ marginTop: 14 }} role="status">
      <p className="small muted">Reading PDFs: {status.done} of {status.total}. Search uses titles until this finishes; the first run takes about a minute.</p>
      <div className="progress"><span style={{ width: `${(100 * status.done) / Math.max(status.total, 1)}%` }} /></div>
    </div>}

    <form className="search" onSubmit={search} role="search">
      <label className="visually-hidden" htmlFor="library-search">Search papers</label>
      <input id="library-search" type="search" value={draft} maxLength={200}
        placeholder="lidar camera calibration by Geiger since 2012"
        onChange={(event) => setDraft(event.target.value)} />
      <button type="submit">Search</button>
    </form>

    <div className="controls">
      {query && (query.terms.length > 0 || query.author || query.year_from || query.year_to) && <div className="parse" aria-label="How the search was read">
        <span>Read as</span>
        {query.terms.length > 0 && <span>keywords {query.terms.map((term) => <span key={term} className="token">{term}</span>)}</span>}
        {query.author && <span>first author <span className="token">{query.author}</span></span>}
        {(query.year_from || query.year_to) && <span>years <span className="token">{query.year_from ?? "…"}–{query.year_to ?? "…"}</span></span>}
      </div>}
      <span className="spacer" />
      {topicName && <span className="small">Topic: <b>{topicName}</b> <button className="link" onClick={() => navigate({ view: "library", q, sort, topic: null })}>clear</button></span>}
      <label>Sort
        <select value={sort} onChange={(event) => navigate({ view: "library", q, sort: event.target.value, topic })}>
          {Object.entries(SORT_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
    </div>

    {library.loading && !library.data && <Loading>Loading papers…</Loading>}
    <ErrorText message={library.error} retry={library.reload} />
    {library.data && <>
      <p className="small muted" style={{ marginTop: 16 }} role="status">
        {q ? `${strong.length} ${strong.length === 1 ? "paper is" : "papers are"} about this` : `${papers.length} papers`}
        {q && weak.length > 0 && `; ${weak.length} more only mention it`}
      </p>
      {visible.length > 0 && <table className={`papers${library.loading ? " stale" : ""}`} aria-busy={library.loading}>
        <thead><tr>
          <th className="pick"><span className="visually-hidden">Select</span></th>
          <th className="label">Paper</th>
          <th className="label author">First author</th>
          <th className="label year">Year</th>
        </tr></thead>
        <tbody>{rows(visible, sort, terms, selected, onToggle)}</tbody>
      </table>}
      {q && weak.length > 0 && <p style={{ marginTop: 14 }}>
        <button className="link" onClick={() => setShowWeak(!showWeak)}>
          {showWeak ? "Hide passing mentions" : `Show ${weak.length} papers that only mention it`}
        </button>
      </p>}
      {papers.length === 0 && <p className="note" style={{ marginTop: 16 }}>No papers match. Try fewer keywords, or check the author spelling.</p>}
    </>}

    {selected.length > 0 && <div className="selection-bar" role="region" aria-label="Selected papers">
      <span>{selected.length} selected {selected.length < 2 ? "· choose one more to compare" : ""}</span>
      <span className="spacer" />
      <button onClick={onClear}>Clear</button>
      <button className="primary" disabled={selected.length < 2} onClick={onCompare}>Compare</button>
    </div>}
  </div>;
}

function rows(papers: PaperRow[], sort: string, terms: string[], selected: string[], onToggle: (id: string) => void) {
  const output = [];
  let group: string | null = null;
  for (const paper of papers) {
    if (sort === "keyword") {
      const keyword = (paper.matched[0] ?? paper.keyphrases[0] ?? "No keywords").toLowerCase();
      if (keyword !== group) {
        group = keyword;
        output.push(<tr key={`group-${keyword}`} className="group"><td colSpan={4} className="label">{keyword}</td></tr>);
      }
    }
    const href = formatRoute({ view: "paper", id: paper.id, tab: "ask", page: paper.evidence?.page ?? 1 });
    output.push(<tr key={paper.id}>
      <td className="pick">
        <input type="checkbox" checked={selected.includes(paper.id)} onChange={() => onToggle(paper.id)}
          aria-label={`Select ${paper.title} for comparison`} disabled={!selected.includes(paper.id) && selected.length >= 4} />
      </td>
      <td>
        <a className="paper-link" href={formatRoute({ view: "paper", id: paper.id, tab: "ask", page: 1 })}>
          <Highlighted text={paper.title} terms={terms} />
        </a>
        {paper.keyphrases.length > 0 && <p className="keywords">
          {paper.keyphrases.map((phrase, index) => {
            const hit = terms.some((term) => phrase.toLowerCase().includes(term.toLowerCase()));
            return <span key={phrase}>{index > 0 && " · "}{hit ? <b>{phrase}</b> : phrase}</span>;
          })}
        </p>}
        {paper.evidence && <p className="snippet">
          <a className="page-ref" href={href}>p.&thinsp;{paper.evidence.page}</a>{" "}
          <Highlighted text={paper.evidence.text} terms={terms} />
        </p>}
        {paper.duplicates.length > 0 && <p className="flag">Possible duplicate of another PDF in the library.</p>}
      </td>
      <td className="author">{paper.first_author ?? <span className="muted">Unknown</span>}</td>
      <td className="year num">{paper.year ?? "—"}</td>
    </tr>);
  }
  return output;
}
