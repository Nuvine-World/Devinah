import { useEffect, useRef, useState } from "react";
import { ErrorText, Loading, PageRef, useResource } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import { checklistMarkdown, download, slug } from "../../lib/text.ts";
import type { Checklist, ChecklistItem } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

const SOURCE: Record<ChecklistItem["source"], string> = {
  reported: "Reported", suggested: "Assumed default", user: "Your item",
};

export function ChecklistPanel({ id, paper, onPage }: PanelProps) {
  const resource = useResource<Checklist>(`/api/papers/${id}/checklist`);
  const [items, setItems] = useState<ChecklistItem[] | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [saveError, setSaveError] = useState("");
  const dirty = useRef(false);

  useEffect(() => {
    if (resource.data) {
      setItems(resource.data.items);
      setSaved(resource.data.saved_at);
      dirty.current = false;
    }
  }, [resource.data]);

  useEffect(() => {
    if (!items || !dirty.current) return;
    const timer = setTimeout(async () => {
      try {
        const result = await api<{ saved_at: string }>(`/api/papers/${id}/checklist`, { method: "PUT", json: { items } });
        setSaved(result.saved_at);
        setSaveError("");
      } catch (reason) {
        setSaveError(reason instanceof Error ? reason.message : "Could not save.");
      }
    }, 600);
    return () => clearTimeout(timer);
  }, [items, id]);

  function update(itemId: string, change: Partial<ChecklistItem>) {
    dirty.current = true;
    setItems((current) => current?.map((item) => (item.id === itemId ? { ...item, ...change } : item)) ?? null);
  }

  function add() {
    dirty.current = true;
    const item: ChecklistItem = {
      id: Math.random().toString(16).slice(2, 12), category: "Your steps", label: "New step", value: "",
      source: "user", status: "user", page: null, done: false, note: "",
    };
    setItems((current) => [...(current ?? []), item]);
  }

  async function reset() {
    if (!confirm("Discard your edits and rebuild the checklist from the audit?")) return;
    await api(`/api/papers/${id}/checklist`, { method: "DELETE" });
    resource.reload();
  }

  if (resource.loading && !items) return <Loading>Building the checklist…</Loading>;
  if (resource.error) return <ErrorText message={resource.error} retry={resource.reload} />;
  if (!items) return null;
  const categories = [...new Set(items.map((item) => item.category))];
  const done = items.filter((item) => item.done).length;

  return <>
    <h2>Reproduction checklist</h2>
    <p className="small muted" style={{ marginTop: 4 }}>
      <span className="source reported" style={{ marginLeft: 0 }}>Reported</span> values come from the paper.{" "}
      <span className="source suggested" style={{ marginLeft: 0 }}>Assumed default</span> values are common starting points,
      not something the authors said. Edits save automatically.
    </p>
    <div className="row" style={{ marginTop: 12 }}>
      <span className="small">{done} of {items.length} done</span>
      <span className="small muted" role="status">{saveError ? "" : saved ? `Saved ${saved.slice(11, 16)} UTC` : "Not saved yet"}</span>
      <span className="spacer" />
      <button onClick={add}>Add step</button>
      <button onClick={() => download(`${slug(paper.title)}-checklist.md`, checklistMarkdown(paper.title, items), "text/markdown")}>Export Markdown</button>
      <button className="link small" onClick={() => void reset()}>Reset</button>
    </div>
    <ErrorText message={saveError} />
    {categories.map((category) => <div key={category} className="checklist-group">
      <h3>{category}</h3>
      {items.filter((item) => item.category === category).map((item) => <div key={item.id} className={`check${item.done ? " done" : ""}`}>
        <input type="checkbox" checked={item.done} aria-label={`Mark “${item.label}” done`}
          onChange={(event) => update(item.id, { done: event.target.checked })} />
        <div>
          <div>
            {item.source === "user"
              ? <input type="text" className="title" value={item.label} aria-label="Step" maxLength={200}
                  onChange={(event) => update(item.id, { label: event.target.value })} style={{ padding: "3px 6px" }} />
              : <span className="title">{item.label}</span>}
            <span className={`source ${item.source}`}>{SOURCE[item.source]}</span>
            {item.page && <> <PageRef page={item.page} onPage={onPage} /></>}
          </div>
          <div className="fields">
            {item.value.length > 48
              ? <textarea className="value" value={item.value} maxLength={1000} aria-label={`Value for ${item.label}`}
                  rows={Math.min(5, Math.ceil(item.value.length / 70))}
                  onChange={(event) => update(item.id, { value: event.target.value })} />
              : <input type="text" className="value" value={item.value} maxLength={1000} aria-label={`Value for ${item.label}`}
                  placeholder="Value" onChange={(event) => update(item.id, { value: event.target.value })} />}
            <input type="text" value={item.note} maxLength={1000} aria-label={`Note for ${item.label}`}
              placeholder="Note" onChange={(event) => update(item.id, { note: event.target.value })} />
          </div>
        </div>
        <button className="remove" aria-label={`Remove “${item.label}”`} title="Remove"
          onClick={() => { dirty.current = true; setItems(items.filter((entry) => entry.id !== item.id)); }}>×</button>
      </div>)}
    </div>)}
  </>;
}
