import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../lib/http.ts";
import type { AuditStatus, Passage, Sentence } from "../types/api.ts";

export function useResource<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<T>(path, { signal: controller.signal })
      .then((value) => setData(value))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Request failed.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [path, revision]);

  const reload = useCallback(() => setRevision((value) => value + 1), []);
  return { data, setData, error, loading, reload };
}

export const STATUS_LABEL: Record<AuditStatus, string> = {
  verified: "Verified",
  ambiguous: "Ambiguous",
  contradictory: "Contradictory",
  not_found: "Not found",
};

export const STATUS_HELP: Record<AuditStatus, string> = {
  verified: "Stated in the paper, and every statement agrees.",
  ambiguous: "Vague, deferred to another paper, or several values given together.",
  contradictory: "Different values for the same setting in different places.",
  not_found: "Not in the extracted text.",
};

export function StatusMark({ status }: { status: AuditStatus }) {
  return <span className={`status ${status}`} title={STATUS_HELP[status]}>{STATUS_LABEL[status]}</span>;
}

export function PageRef({ page, onPage }: { page: number | null | undefined; onPage: (page: number) => void }) {
  if (!page) return null;
  return <button type="button" className="page-ref" onClick={() => onPage(page)} title={`Open page ${page} in the PDF`}>
    p.&thinsp;{page}
  </button>;
}

export function Loading({ children = "Working…" }: { children?: ReactNode }) {
  return <p className="muted" role="status">{children}</p>;
}

export function ErrorText({ message, retry }: { message: string; retry?: () => void }) {
  if (!message) return null;
  return <p className="error" role="alert">{message} {retry && <button className="link" onClick={retry}>Try again</button>}</p>;
}

export function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return <ul className="notes">{notes.map((note) => <li key={note}>{note}</li>)}</ul>;
}

export function ModelToggle({ model, value, onChange }: {
  model: string | null; value: boolean; onChange: (value: boolean) => void;
}) {
  if (!model) {
    return <p className="model-line">No language model set · answers are quoted from the paper.{" "}
      <a href="#/settings">Settings</a></p>;
  }
  return <label className="model-line">
    <input type="checkbox" checked={value} onChange={(event) => onChange(event.target.checked)} />
    Write with {model}
  </label>;
}

const SUPPORT_TITLE: Record<string, string> = {
  weak: "Shares few words with the cited passage. Check it.",
  uncited: "No citation. Treat as unverified.",
};

/** Sentences with page chips; unsupported sentences are visibly marked. */
export function Answer({ sentences, passages, onPage }: {
  sentences: Sentence[]; passages: Passage[]; onPage: (page: number) => void;
}) {
  if (sentences.length && sentences.every((sentence) => sentence.support === "quoted")) {
    // Verbatim quotes stay separate, so they never read as one composed answer.
    return <div className="answer">
      {sentences.map((sentence, index) => {
        const passage = passages[sentence.citations[0] - 1];
        return <blockquote key={index} className="quote" style={{ margin: "8px 0 0" }}>
          “{sentence.text}”{" "}
          {passage && <button type="button" className="cite" onClick={() => onPage(passage.page)}
            title={`Source ${sentence.citations[0]}${passage.section ? ` · ${passage.section}` : ""}`}>p{passage.page}</button>}
        </blockquote>;
      })}
    </div>;
  }
  return <p className="answer">
    {sentences.map((sentence, index) => <span key={index}>
      <span className={`s-${sentence.support}`} title={SUPPORT_TITLE[sentence.support]}>{sentence.text}</span>
      {sentence.citations.map((number) => {
        const passage = passages[number - 1];
        if (!passage) return null;
        return <button key={number} type="button" className="cite" onClick={() => onPage(passage.page)}
          title={`Source ${number}: page ${passage.page}${passage.section ? ` · ${passage.section}` : ""}`}>
          {number}·p{passage.page}
        </button>;
      })}{" "}
    </span>)}
  </p>;
}

export function Sources({ passages, onPage, label = "Sources" }: {
  passages: Passage[]; onPage: (page: number) => void; label?: string;
}) {
  if (!passages.length) return null;
  return <details open={passages.length <= 3}>
    <summary className="label">{label} ({passages.length})</summary>
    <ol className="sources">
      {passages.map((passage) => <li key={passage.n}>
        <span className="n">[{passage.n}]</span>
        <span>
          <span className="where"><PageRef page={passage.page} onPage={onPage} />{passage.section ? ` · ${passage.section}` : ""}</span>
          {passage.text}
        </span>
      </li>)}
    </ol>
  </details>;
}
