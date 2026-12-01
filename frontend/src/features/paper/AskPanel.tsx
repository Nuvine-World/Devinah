import { useState } from "react";
import type { FormEvent } from "react";
import { Answer, ModelToggle, Notes, Sources } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import type { AskResult } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

const PROMPTS = [
  "What problem does this paper solve?",
  "Which datasets are used?",
  "What is the architecture?",
  "What are the training settings?",
  "How is it evaluated?",
  "What are the limitations?",
];

const INTENT_LABEL: Record<string, string> = {
  summary: "a summary", contribution: "the contribution", datasets: "datasets",
  architecture: "the architecture", hyperparameters: "hyperparameters", training: "training details",
  evaluation: "evaluation", limitations: "limitations", definition: "a definition", general: "a general question",
};

type Exchange = { id: number; question: string; result?: AskResult; error?: string };

export function AskResultView({ result, onPage }: { result: AskResult; onPage: (page: number) => void }) {
  const how = result.mode === "model" ? `Written by ${result.model} from the passages below` : "Quoted from the paper";
  const reading = result.intent.label === "general"
    ? "Read as a general question"
    : `Read as a question about ${INTENT_LABEL[result.intent.label] ?? result.intent.label}`;
  return <>
    <p className="how">{reading} · {how}</p>
    {result.status === "insufficient_evidence"
      ? <div className="note warn" style={{ marginTop: 10 }}>
          <b>Insufficient evidence.</b> The paper’s extracted text does not support an answer, so none is given.
          {result.passages.length > 0 && " The closest passages are below if you want to check."}
        </div>
      : <Answer sentences={result.sentences} passages={result.passages} onPage={onPage} />}
    <Notes notes={result.notes} />
    <div style={{ marginTop: 10 }}>
      <Sources passages={result.passages} onPage={onPage} label={result.status === "answered" ? "Sources" : "Closest passages"} />
    </div>
  </>;
}

export function AskPanel({ id, model, onPage }: PanelProps) {
  const [question, setQuestion] = useState("");
  const [useModel, setUseModel] = useState(true);
  const [history, setHistory] = useState<Exchange[]>([]);
  const [busy, setBusy] = useState(false);

  async function ask(text: string) {
    const value = text.trim();
    if (value.length < 2 || busy) return;
    const entry: Exchange = { id: Date.now(), question: value };
    setHistory((items) => [entry, ...items]);
    setBusy(true);
    try {
      const result = await api<AskResult>(`/api/papers/${id}/ask`, { method: "POST", json: { question: value, use_model: useModel } });
      setHistory((items) => items.map((item) => (item.id === entry.id ? { ...item, result } : item)));
      setQuestion("");
    } catch (reason) {
      const error = reason instanceof Error ? reason.message : "Could not answer.";
      setHistory((items) => items.map((item) => (item.id === entry.id ? { ...item, error } : item)));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  return <>
    <form className="ask-form" onSubmit={submit}>
      <label className="label" htmlFor="ask-input">Ask this paper</label>
      <textarea id="ask-input" rows={2} maxLength={500} value={question} placeholder="Which optimizer and learning rate did they use?"
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void ask(question); } }} />
      <div className="row">
        <button type="submit" className="primary" disabled={busy || question.trim().length < 2}>{busy ? "Reading…" : "Ask"}</button>
        <ModelToggle model={model} value={useModel} onChange={setUseModel} />
      </div>
      <div className="prompts">
        {PROMPTS.map((prompt) => <button key={prompt} type="button" className="link" disabled={busy} onClick={() => void ask(prompt)}>{prompt}</button>)}
      </div>
    </form>
    {history.map((item) => <article key={item.id} className="exchange" aria-live="polite">
      <p className="question">{item.question}</p>
      {!item.result && !item.error && <p className="how" role="status">Finding passages…</p>}
      {item.error && <p className="error" role="alert">{item.error}</p>}
      {item.result && <AskResultView result={item.result} onPage={onPage} />}
    </article>)}
  </>;
}
