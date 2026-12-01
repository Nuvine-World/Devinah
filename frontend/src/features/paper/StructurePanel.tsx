import { useState } from "react";
import { ErrorText, PageRef } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import type { Table } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

const METADATA_LABELS: Record<string, string> = {
  title: "PDF title", author: "PDF author", subject: "Subject", keywords: "Keywords",
  creator: "Created with", producer: "Producer", creationDate: "Created",
};

function pdfDate(value: string): string {
  const match = /D:(\d{4})(\d{2})(\d{2})/.exec(value);
  return match ? `${match[1]}-${match[2]}-${match[3]}` : value;
}

export function StructurePanel({ id, paper, onPage }: PanelProps) {
  const [tables, setTables] = useState<Table[] | null>(null);
  const [state, setState] = useState({ busy: false, error: "" });

  async function loadTables() {
    setState({ busy: true, error: "" });
    try {
      setTables((await api<{ tables: Table[] }>(`/api/papers/${id}/tables`)).tables);
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Could not read tables." });
    }
  }

  const figures = paper.captions.filter((caption) => caption.kind === "figure");
  const tableCaptions = paper.captions.filter((caption) => caption.kind === "table");
  return <>
    <section>
      <h2>Document</h2>
      <dl className="facts small">
        <dt>File</dt><dd className="mono">{paper.filename}</dd>
        <dt>Title from</dt><dd>{{ pdf: "Largest text on page 1", metadata: "PDF metadata", filename: "File name" }[paper.title_source]}</dd>
        {paper.byline && <><dt>Byline</dt><dd>{paper.byline}</dd></>}
        <dt>Length</dt><dd>{paper.pages} pages · {paper.words.toLocaleString()} words of body text</dd>
        {Object.entries(paper.metadata).map(([key, value]) => <span key={key} style={{ display: "contents" }}>
          <dt>{METADATA_LABELS[key] ?? key}</dt><dd>{key === "creationDate" ? pdfDate(value) : value}</dd>
        </span>)}
        {paper.author_keywords.length > 0 && <><dt>Author keywords</dt><dd>{paper.author_keywords.join(" · ")}</dd></>}
        <dt>Key phrases</dt><dd>{paper.keyphrases.join(" · ")} <span className="muted">(YAKE)</span></dd>
      </dl>
    </section>
    <section>
      <h2>Outline</h2>
      {paper.sections.length === 0 && <p className="muted" style={{ marginTop: 8 }}>No headings were detected in this PDF.</p>}
      <ol className="outline">
        {paper.sections.map((section, index) => <li key={index} className={`level-${Math.min(section.level, 4)}`}>
          <span>{section.title}</span><PageRef page={section.page} onPage={onPage} />
        </li>)}
      </ol>
    </section>
    <section>
      <h2>Tables</h2>
      <ol className="outline">
        {tableCaptions.map((caption, index) => <li key={index}><span className="serif">{caption.text}</span><PageRef page={caption.page} onPage={onPage} /></li>)}
      </ol>
      {!tables && <p style={{ marginTop: 10 }}>
        <button onClick={() => void loadTables()} disabled={state.busy}>{state.busy ? "Reading tables…" : "Extract table cells"}</button>
      </p>}
      <ErrorText message={state.error} />
      {tables && tables.length === 0 && <p className="muted" style={{ marginTop: 8 }}>No ruled tables could be read as cells.</p>}
      {tables?.map((table, index) => <figure key={index} style={{ margin: "16px 0 0" }}>
        <figcaption className="small"><PageRef page={table.page} onPage={onPage} /> {table.caption ?? "Untitled table"}</figcaption>
        <div className="data-table"><table><tbody>
          {table.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>)}
        </tbody></table></div>
      </figure>)}
    </section>
    <section>
      <h2>Figures</h2>
      {figures.length === 0 && <p className="muted" style={{ marginTop: 8 }}>No figure captions found.</p>}
      <ol className="outline">
        {figures.map((caption, index) => <li key={index}><span className="serif">{caption.text}</span><PageRef page={caption.page} onPage={onPage} /></li>)}
      </ol>
    </section>
    <section>
      <details>
        <summary><h2 style={{ display: "inline" }}>References ({paper.references.length})</h2></summary>
        <ol className="refs">{paper.references.map((reference, index) => <li key={index}>{reference}</li>)}</ol>
      </details>
    </section>
  </>;
}
