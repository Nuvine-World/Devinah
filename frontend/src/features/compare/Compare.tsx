import { useEffect, useState } from "react";
import { ErrorText, Loading, ModelToggle, Notes, StatusMark } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import { formatRoute } from "../../lib/route.ts";
import type { CompareResult, ComparePaper } from "../../types/api.ts";

const ASPECTS: [keyof ComparePaper["aspects"], string][] = [
  ["problem", "Problem"], ["method", "Method"], ["data", "Data"], ["results", "Results"], ["limitations", "Limitations"],
];
const SETTINGS: [string, string][] = [
  ["datasets", "Datasets"], ["metrics", "Metrics"], ["backbone", "Backbone"], ["optimizer", "Optimizer"],
  ["learning_rate", "Learning rate"], ["batch_size", "Batch size"], ["epochs", "Training length"],
];

export function Compare({ ids, model, onClear }: { ids: string[]; model: string | null; onClear: () => void }) {
  const [useModel, setUseModel] = useState(false);
  const [result, setResult] = useState<CompareResult | null>(null);
  const [state, setState] = useState({ busy: false, error: "" });

  async function run(withModel: boolean) {
    setState({ busy: true, error: "" });
    try {
      setResult(await api<CompareResult>("/api/compare", { method: "POST", json: { paper_ids: ids, use_model: withModel } }));
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Could not compare." });
    }
  }

  useEffect(() => {
    setResult(null);
    if (ids.length >= 2) void run(false);
    // Run once per selection; the model run is explicit.
  }, [ids.join(",")]);

  if (ids.length < 2) {
    return <div className="page">
      <header className="page-head"><h1>Compare</h1></header>
      <p className="lede">Select two to four papers in the <a href="#/library">Library</a> with the checkboxes,
        then choose Compare. Evidence is gathered from each paper separately before anything is set side by side.</p>
    </div>;
  }

  const open = (id: string, page: number | null) => formatRoute({ view: "paper", id, tab: "ask", page: page ?? 1 });
  return <div className="page" style={{ maxWidth: 1400 }}>
    <header className="page-head">
      <div><h1>Compare</h1><p className="sub">{ids.length} papers · evidence gathered separately from each</p></div>
      <button onClick={onClear}>Clear selection</button>
    </header>
    <div className="row" style={{ marginTop: 14 }}>
      <ModelToggle model={model} value={useModel} onChange={setUseModel} />
      {model && <button className="primary" disabled={state.busy || !useModel} onClick={() => void run(true)}>
        {state.busy ? "Comparing…" : "Write comparison"}</button>}
    </div>
    {state.busy && !result && <Loading>Reading each paper…</Loading>}
    <ErrorText message={state.error} />
    {result && <>
      {result.synthesis.length > 0 && <section>
        <p className="synthesis">
          {result.synthesis.map((sentence, index) => <span key={index}>
            <span className={sentence.support === "uncited" ? "s-uncited" : undefined}>{sentence.text}</span>
            {sentence.papers.map((letter) => <span key={letter} className="cite">{letter}</span>)}{" "}
          </span>)}
        </p>
        <p className="small muted" style={{ marginTop: 6 }}>Written by {result.model} from the per-paper statements in the table.</p>
      </section>}
      <Notes notes={result.notes} />
      <div className="compare-wrap">
        <table className="compare">
          <thead><tr>
            <th><span className="visually-hidden">Aspect</span></th>
            {result.papers.map((paper) => <th key={paper.id}>
              <span className="letter">{paper.letter}</span>
              <a href={open(paper.id, 1)} style={{ color: "inherit", textDecoration: "none" }}>{paper.title}</a>
              <div className="small muted" style={{ fontFamily: "var(--sans)", fontWeight: 400, marginTop: 4 }}>
                {paper.first_author ?? "Unknown"}{paper.year ? `, ${paper.year}` : ""}</div>
            </th>)}
          </tr></thead>
          <tbody>
            {ASPECTS.map(([key, label]) => <tr key={key}>
              <th scope="row" className="label">{label}</th>
              {result.papers.map((paper) => {
                const cell = paper.aspects[key];
                if (!cell.text) return <td key={paper.id} className="empty">Not stated in the passages found.</td>;
                return <td key={paper.id}>
                  <span className={cell.support === "weak" ? "s-weak" : undefined}>{cell.text}</span>{" "}
                  {cell.page && <a className="page-ref" href={open(paper.id, cell.page)}>p.&thinsp;{cell.page}</a>}
                </td>;
              })}
            </tr>)}
            <tr className="divider"><th colSpan={result.papers.length + 1} className="label">Reported settings</th></tr>
            {SETTINGS.map(([key, label]) => <tr key={key} className="setting">
              <th scope="row" className="label">{label}</th>
              {result.papers.map((paper) => {
                const setting = paper.settings[key];
                return <td key={paper.id}>
                  {setting?.value ?? <span className="muted">—</span>}
                  {setting && <div style={{ marginTop: 4 }}><StatusMark status={setting.status} />{" "}
                    {setting.page && <a className="page-ref" href={open(paper.id, setting.page)}>p.&thinsp;{setting.page}</a>}</div>}
                </td>;
              })}
            </tr>)}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ marginTop: 12 }}>
        {result.mode === "model" ? `Cells written by ${result.model} from each paper's own passages; citations checked.` : "Cells are sentences quoted from each paper."}
      </p>
    </>}
  </div>;
}
