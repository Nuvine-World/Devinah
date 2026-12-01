import { useEffect, useState } from "react";
import { ErrorText, Loading, useResource } from "../../components/ui.tsx";
import { formatRoute, navigate } from "../../lib/route.ts";
import type { PaperTab } from "../../lib/route.ts";
import type { PaperDetail } from "../../types/api.ts";
import { AskPanel } from "./AskPanel.tsx";
import { AuditPanel } from "./AuditPanel.tsx";
import { ChecklistPanel } from "./ChecklistPanel.tsx";
import { ExplainPanel } from "./ExplainPanel.tsx";
import { FlashcardsPanel } from "./FlashcardsPanel.tsx";
import { RelatedPanel } from "./RelatedPanel.tsx";
import { StructurePanel } from "./StructurePanel.tsx";
import { SummaryPanel } from "./SummaryPanel.tsx";

const TABS: { id: PaperTab; label: string }[] = [
  { id: "ask", label: "Ask" },
  { id: "summary", label: "Summary" },
  { id: "explain", label: "Explain" },
  { id: "flashcards", label: "Flashcards" },
  { id: "audit", label: "Reproducibility" },
  { id: "checklist", label: "Checklist" },
  { id: "structure", label: "Structure" },
  { id: "related", label: "Related" },
];

export function PaperView({ id, tab, page, model }: { id: string; tab: PaperTab; page: number; model: string | null }) {
  const detail = useResource<PaperDetail>(`/api/papers/${id}`);
  const [visited, setVisited] = useState<PaperTab[]>([tab]);
  useEffect(() => setVisited([tab]), [id]);
  useEffect(() => setVisited((tabs) => (tabs.includes(tab) ? tabs : [...tabs, tab])), [tab]);

  const openPage = (target: number) => navigate({ view: "paper", id, tab, page: target });
  const paper = detail.data;
  if (detail.error) return <div className="page"><ErrorText message={detail.error} retry={detail.reload} /></div>;
  if (!paper) return <div className="page"><Loading>Opening paper…</Loading></div>;

  const props = { id, paper, model, onPage: openPage };
  return <div className="paper">
    <header className="paper-head">
      <a className="back" href="#/library">← Library</a>
      <h1>{paper.title}</h1>
      <div className="meta">
        <span><b>{paper.first_author ?? "Unknown author"}</b>{paper.byline && paper.byline.includes(",") ? " et al." : ""}</span>
        {paper.year && <span>{paper.year}</span>}
        <span>{paper.pages} pages</span>
        {paper.topic && <a href={formatRoute({ view: "library", q: "", sort: "author", topic: paper.topic.id })}>
          Topic: {paper.topic.terms.join(" · ")}</a>}
        <span className="muted">{(paper.author_keywords.length ? paper.author_keywords : paper.keyphrases).slice(0, 6).join(" · ")}</span>
      </div>
      {paper.duplicates.length > 0 && <p className="flag">
        Looks like the same paper as{" "}
        {paper.duplicates.map((twin, index) => <span key={twin.id}>{index > 0 && ", "}
          <a href={formatRoute({ view: "paper", id: twin.id, tab: "ask", page: 1 })}>{twin.title} ({twin.year ?? "n.d."})</a></span>)}.
      </p>}
    </header>
    <div className="reader">
      <section className="pdf" aria-label="PDF">
        <iframe key={`${id}-${page}`} title={`${paper.title}, page ${page}`} src={`/api/papers/${id}/pdf#page=${page}`} />
      </section>
      <section className="tools">
        <nav className="tabs" aria-label="Paper tools">
          {TABS.map((item) => <a key={item.id} href={formatRoute({ view: "paper", id, tab: item.id, page })}
            aria-current={item.id === tab ? "page" : undefined}>{item.label}</a>)}
        </nav>
        {visited.map((item) => <div key={item} className="panel" hidden={item !== tab}>
          {item === "ask" && <AskPanel {...props} />}
          {item === "summary" && <SummaryPanel {...props} />}
          {item === "explain" && <ExplainPanel {...props} />}
          {item === "flashcards" && <FlashcardsPanel {...props} />}
          {item === "audit" && <AuditPanel {...props} />}
          {item === "checklist" && <ChecklistPanel {...props} />}
          {item === "structure" && <StructurePanel {...props} />}
          {item === "related" && <RelatedPanel {...props} />}
        </div>)}
      </section>
    </div>
  </div>;
}

export type PanelProps = { id: string; paper: PaperDetail; model: string | null; onPage: (page: number) => void };
