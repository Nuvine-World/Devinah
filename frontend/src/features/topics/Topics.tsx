import { useState } from "react";
import { ErrorText, Loading, useResource } from "../../components/ui.tsx";
import { formatRoute } from "../../lib/route.ts";
import type { TopicsResult } from "../../types/api.ts";

export function Topics() {
  const topics = useResource<TopicsResult>("/api/topics");
  const [expanded, setExpanded] = useState<number[]>([]);
  const data = topics.data;
  return <div className="page">
    <header className="page-head">
      <div><h1>Topics</h1><p className="sub">{data ? `${data.topics.length} topics across your library` : " "}</p></div>
    </header>
    <p className="lede">
      Found by a topic model (non-negative matrix factorization over TF-IDF) trained on your papers. Each topic is
      named by its strongest terms. It is retrained when papers are added, so topics follow your collection.
    </p>
    {topics.loading && !data && <Loading>Loading topics…</Loading>}
    <ErrorText message={topics.error} retry={topics.reload} />
    {data && data.index.state !== "ready" && <p className="note" style={{ marginTop: 16 }}>Topics appear when the library has been indexed.</p>}
    {data?.topics.map((topic) => {
      const open = expanded.includes(topic.id);
      const shown = open ? topic.papers : topic.papers.slice(0, 8);
      return <section key={topic.id} className="topic">
        <div>
          <h2>{topic.terms.slice(0, 4).join(" · ")}</h2>
          <p className="count">{topic.papers.length} papers · also {topic.terms.slice(4).join(", ")}</p>
          <p style={{ marginTop: 8 }}><a href={formatRoute({ view: "library", q: "", sort: "author", topic: topic.id })}>Open in library →</a></p>
        </div>
        <div>
          <ol>
            {shown.map((paper) => <li key={paper.id}>
              <a href={formatRoute({ view: "paper", id: paper.id, tab: "ask", page: 1 })}>{paper.title}</a>
              <span>{paper.first_author ?? "Unknown"}{paper.year ? `, ${paper.year}` : ""}</span>
            </li>)}
          </ol>
          {topic.papers.length > 8 && <button className="link small" onClick={() => setExpanded(open ? expanded.filter((id) => id !== topic.id) : [...expanded, topic.id])}>
            {open ? "Show fewer" : `Show all ${topic.papers.length}`}</button>}
        </div>
      </section>;
    })}
  </div>;
}
