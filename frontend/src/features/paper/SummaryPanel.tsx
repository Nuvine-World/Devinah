import { useState } from "react";
import { ErrorText, Loading, PageRef, useResource } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import type { AskResult, SummaryResult } from "../../types/api.ts";
import { AskResultView } from "./AskPanel.tsx";
import type { PanelProps } from "./PaperView.tsx";

export function SummaryPanel({ id, model, onPage }: PanelProps) {
  const summary = useResource<SummaryResult>(`/api/papers/${id}/summary`);
  const [written, setWritten] = useState<AskResult | null>(null);
  const [state, setState] = useState({ busy: false, error: "" });

  async function writeSummary() {
    setState({ busy: true, error: "" });
    try {
      setWritten(await api<AskResult>(`/api/papers/${id}/ask`, {
        method: "POST", json: { question: "Summarize this paper", use_model: true },
      }));
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Could not summarize." });
    }
  }

  if (summary.loading && !summary.data) return <Loading>Ranking sentences…</Loading>;
  if (summary.error) return <ErrorText message={summary.error} retry={summary.reload} />;
  const data = summary.data;
  if (!data) return null;
  return <>
    <section>
      <h2>Key sentences</h2>
      <p className="small muted" style={{ marginTop: 4 }}>
        Chosen by TextRank: sentences most similar to the rest of the paper, with near-duplicates removed.
        Each is quoted verbatim.
      </p>
      <ol className="sources">
        {data.key_sentences.map((sentence, index) => <li key={index}>
          <span className="n">{index + 1}</span>
          <span><span className="where"><PageRef page={sentence.page} onPage={onPage} /> · {sentence.section}</span>{sentence.text}</span>
        </li>)}
      </ol>
      {model && <div style={{ marginTop: 16 }}>
        <button onClick={() => void writeSummary()} disabled={state.busy}>{state.busy ? "Writing…" : `Write a cited summary with ${model}`}</button>
        <ErrorText message={state.error} />
        {written && <div className="exchange"><AskResultView result={written} onPage={onPage} /></div>}
      </div>}
    </section>
    {data.abstract && <section>
      <h2>Abstract</h2>
      <p className="quote" style={{ marginTop: 8 }}>{data.abstract.text}</p>
      <p className="small" style={{ marginTop: 6 }}><PageRef page={data.abstract.page} onPage={onPage} /></p>
    </section>}
  </>;
}
