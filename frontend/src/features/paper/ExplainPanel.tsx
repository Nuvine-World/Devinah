import { useState } from "react";
import type { FormEvent } from "react";
import { Answer, ErrorText, Loading, ModelToggle, Notes, PageRef, Sources, useResource } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import type { ExplainResult, GlossaryEntry } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

export function ExplainPanel({ id, model, onPage }: PanelProps) {
  const glossary = useResource<{ terms: GlossaryEntry[] }>(`/api/papers/${id}/glossary`);
  const [concept, setConcept] = useState("");
  const [useModel, setUseModel] = useState(true);
  const [result, setResult] = useState<ExplainResult | null>(null);
  const [state, setState] = useState({ busy: false, error: "" });

  async function explain(value: string) {
    const text = value.trim();
    if (!text) return;
    setConcept(text);
    setState({ busy: true, error: "" });
    try {
      setResult(await api<ExplainResult>(`/api/papers/${id}/explain`, { method: "POST", json: { concept: text, use_model: useModel } }));
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Could not explain." });
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void explain(concept);
  }

  return <>
    <form className="ask-form" onSubmit={submit}>
      <label className="label" htmlFor="concept-input">Explain a concept</label>
      <div className="search" style={{ marginTop: 0 }}>
        <input id="concept-input" type="text" value={concept} maxLength={120} placeholder="pillar, BEV, non-maximum suppression"
          onChange={(event) => setConcept(event.target.value)} />
        <button type="submit" className="primary" disabled={state.busy || !concept.trim()}>{state.busy ? "Looking…" : "Explain"}</button>
      </div>
      <ModelToggle model={model} value={useModel} onChange={setUseModel} />
    </form>
    <ErrorText message={state.error} />
    {result && <article className="exchange">
      <p className="question">{result.concept}</p>
      {result.glossary.map((entry) => <p key={entry.term} style={{ marginTop: 8 }}>
        <b>{entry.term}</b>{entry.expansion && <> — {entry.expansion}</>}{" "}
        <PageRef page={entry.page} onPage={onPage} />
      </p>)}
      {result.status === "not_found" && <div className="note warn" style={{ marginTop: 10 }}>
        This paper does not mention “{result.concept}” in its extracted text.
      </div>}
      {result.sentences.length > 0 && <>
        <p className="how" style={{ marginTop: 10 }}>{result.mode === "model" ? `Written by ${result.model} from the paper` : "Quoted from the paper"}</p>
        <Answer sentences={result.sentences} passages={result.passages} onPage={onPage} />
      </>}
      {result.background && <div className="note" style={{ marginTop: 10 }}>
        <span className="label">General background, not from this paper</span>
        <p className="serif" style={{ marginTop: 4, fontSize: 15 }}>{result.background}</p>
      </div>}
      <Notes notes={result.notes} />
      <div style={{ marginTop: 10 }}><Sources passages={result.passages} onPage={onPage} /></div>
    </article>}

    <section style={{ marginTop: 28 }}>
      <h2>Defined in this paper</h2>
      <p className="small muted" style={{ marginTop: 4 }}>
        Abbreviations found with the Schwartz–Hearst algorithm, and definitions whose subject spaCy parsed as
        a noun phrase. Select a term to explain it.
      </p>
      {glossary.loading && <Loading>Reading definitions…</Loading>}
      <ErrorText message={glossary.error} retry={glossary.reload} />
      {glossary.data && glossary.data.terms.length === 0 && <p className="muted" style={{ marginTop: 8 }}>No abbreviations or definitions found.</p>}
      <ul className="terms">
        {glossary.data?.terms.slice(0, 40).map((entry) => <li key={entry.term}>
          <button className="link term" onClick={() => void explain(entry.term)}>{entry.term}</button>
          <span className="def">{entry.expansion ?? entry.definition?.text}</span>
          <PageRef page={entry.definition?.page ?? entry.page} onPage={onPage} />
        </li>)}
      </ul>
    </section>
  </>;
}
