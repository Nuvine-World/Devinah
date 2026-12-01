import { useState } from "react";
import { ErrorText, Loading, Notes, PageRef, STATUS_LABEL, StatusMark, useResource } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import { formatRoute } from "../../lib/route.ts";
import type { AuditField, AuditResult, AuditStatus } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

const TEXT_FIELDS = new Set(["architecture", "data_splits", "preprocessing"]);

export function AuditPanel({ id, model, onPage }: PanelProps) {
  const audit = useResource<AuditResult>(`/api/papers/${id}/reproducibility`);
  const [state, setState] = useState({ busy: false, error: "" });

  async function review() {
    setState({ busy: true, error: "" });
    try {
      audit.setData(await api<AuditResult>(`/api/papers/${id}/reproducibility?review=true`));
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Review failed." });
    }
  }

  if (audit.loading && !audit.data) return <Loading>Reading the paper for settings…</Loading>;
  if (audit.error) return <ErrorText message={audit.error} retry={audit.reload} />;
  const data = audit.data;
  if (!data) return null;
  const categories = [...new Set(data.fields.map((field) => field.category))];
  const reviewed = data.fields.find((field) => field.reviewed_by !== "rules")?.reviewed_by;

  return <>
    <h2>Reproducibility audit</h2>
    <p className="small muted" style={{ marginTop: 4 }}>
      Found with pattern rules and spaCy phrase matching. Every value links to the sentence it came from.
      {reviewed ? ` Labels reviewed by ${reviewed} using only those sentences.` : ""}
    </p>
    <div className="legend" style={{ marginTop: 12 }}>
      {(Object.keys(STATUS_LABEL) as AuditStatus[]).map((status) => <span key={status} className="small">
        <StatusMark status={status} /> <span className="muted">{data.counts[status]}</span>
      </span>)}
    </div>
    {data.survey && <p className="note warn" style={{ marginTop: 12 }}>
      This looks like a survey. Settings it mentions usually describe other papers’ work.
    </p>}
    <div className="row" style={{ marginTop: 12 }}>
      <a href={formatRoute({ view: "paper", id, tab: "checklist", page: 1 })}>Open the editable checklist →</a>
      <span className="spacer" />
      {model && <button onClick={() => void review()} disabled={state.busy}>{state.busy ? "Reviewing…" : `Review labels with ${model}`}</button>}
    </div>
    <ErrorText message={state.error} />
    <Notes notes={data.notes} />
    <table className="audit" style={{ marginTop: 6 }}>
      {categories.map((category) => <tbody key={category}>
        <tr><th scope="rowgroup" colSpan={3} className="label">{category}</th></tr>
        {data.fields.filter((field) => field.category === category).map((field) => <Row key={field.key} field={field} onPage={onPage} />)}
      </tbody>)}
    </table>
  </>;
}

function Row({ field, onPage }: { field: AuditField; onPage: (page: number) => void }) {
  const [open, setOpen] = useState(false);
  const evidence = field.evidence[0];
  return <tr>
    <td className="field">{field.label}</td>
    <td className="state"><StatusMark status={field.status} /></td>
    <td>
      {field.value
        ? <div className={`value${TEXT_FIELDS.has(field.key) ? " text" : ""}`}>{field.value}</div>
        : <div className="muted small">Suggested default: {field.default}</div>}
      {field.note && <p className="small" style={{ marginTop: 4, color: "var(--warn)" }}>{field.note}</p>}
      {evidence && <p className="evidence">
        <PageRef page={evidence.page} onPage={onPage} /> “{evidence.text}”
        {field.evidence.length > 1 && <> <button className="link small" onClick={() => setOpen(!open)}>{open ? "less" : `+${field.evidence.length - 1}`}</button></>}
      </p>}
      {open && field.evidence.slice(1).map((item, index) => <p key={index} className="evidence">
        <PageRef page={item.page} onPage={onPage} /> “{item.text}”
      </p>)}
    </td>
  </tr>;
}
