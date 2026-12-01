import { ErrorText, Loading, useResource } from "../../components/ui.tsx";
import { formatRoute } from "../../lib/route.ts";
import type { Brief, RelatedResult } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

function link(paper: Brief) {
  return formatRoute({ view: "paper", id: paper.id, tab: "related", page: 1 });
}

function Byline({ paper }: { paper: Brief }) {
  return <span className="small muted"> — {paper.first_author ?? "Unknown"}{paper.year ? `, ${paper.year}` : ""}</span>;
}

export function RelatedPanel({ id }: PanelProps) {
  const related = useResource<RelatedResult>(`/api/papers/${id}/related`);
  if (related.loading && !related.data) return <Loading>Comparing with the library…</Loading>;
  if (related.error) return <ErrorText message={related.error} retry={related.reload} />;
  const data = related.data;
  if (!data) return null;
  if (data.pending) return <p className="note">The library is still being indexed. Related papers appear when it finishes.</p>;
  return <>
    <section>
      <h2>Similar papers</h2>
      <p className="small muted" style={{ marginTop: 4 }}>
        Cosine similarity of LSA vectors (TruncatedSVD over TF-IDF, trained on your library). Shared terms explain the match.
      </p>
      {data.similar.length === 0 && <p className="muted" style={{ marginTop: 8 }}>Nothing in the library is close to this paper.</p>}
      <ul className="related">
        {data.similar.map((paper) => <li key={paper.id}>
          <span className="score">{paper.score.toFixed(2)}</span>
          <span>
            <a href={link(paper)}>{paper.title}</a><Byline paper={paper} />
            {paper.shared.length > 0 && <span className="keywords" style={{ display: "block" }}>shares: {paper.shared.join(" · ")}</span>}
          </span>
        </li>)}
      </ul>
    </section>
    <section>
      <h2>Cites, from your library</h2>
      <p className="small muted" style={{ marginTop: 4 }}>Reference entries matched to library titles with RapidFuzz.</p>
      {data.cites.length === 0 ? <p className="muted" style={{ marginTop: 8 }}>No references match papers in the library.</p>
        : <ul className="plain-list">{data.cites.map((paper) => <li key={paper.id}><a href={link(paper)}>{paper.title}</a><Byline paper={paper} /></li>)}</ul>}
    </section>
    <section>
      <h2>Cited by, in your library</h2>
      {data.cited_by.length === 0 ? <p className="muted" style={{ marginTop: 8 }}>No library paper cites this one.</p>
        : <ul className="plain-list">{data.cited_by.map((paper) => <li key={paper.id}><a href={link(paper)}>{paper.title}</a><Byline paper={paper} /></li>)}</ul>}
    </section>
  </>;
}
