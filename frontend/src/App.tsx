import { useCallback, useEffect, useRef, useState } from "react";
import { fetchReadiness } from "./lib/api";
import type { Readiness } from "./types/health";

export function App() {
  const [report, setReport] = useState<Readiness | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const active = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setLoading(true);
    setError(null);
    setReport(null);
    const timeout = setTimeout(() => controller.abort("timeout"), 35000);
    try {
      const result = await fetchReadiness(controller.signal);
      if (!controller.signal.aborted) setReport(result);
    } catch {
      if (controller.signal.reason === "timeout") {
        setError("The connection check timed out. Check the local services and try again.");
      } else if (!controller.signal.aborted) {
        setError("Cannot reach the Devinah API. Start the backend, then check again.");
      }
    } finally {
      clearTimeout(timeout);
      if (active.current === controller) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => active.current?.abort();
  }, [refresh]);

  const status = loading ? "Checking connection" : error ? "API unavailable" :
    report?.status === "ready" ? "Local services ready" : "Setup needed";

  return (
    <div className="workspace">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Devinah home"><span className="brand-mark">d.</span>devinah</a>
        <span className="local-label">LOCAL RESEARCH WORKSPACE</span>
      </header>
      <main>
        <section className="intro">
          <p className="eyebrow">READ. UNDERSTAND. REPRODUCE.</p>
          <h1>Good research starts<br />with the evidence.</h1>
          <p className="lede">A home for your papers, the questions they raise, and the details that make a method reproducible.</p>
        </section>
        <section className="connection" aria-labelledby="connection-title" aria-busy={loading}>
          <div className="connection-heading">
            <div><p className="eyebrow">YOUR WORKSPACE</p><h2 id="connection-title">Local connection</h2></div>
            <button onClick={() => void refresh()} disabled={loading}>{loading ? "Checking…" : "Check again"}</button>
          </div>
          <p className={`status ${report?.status === "ready" ? "ready" : ""}`} role="status">{status}</p>
          {error && <p role="alert" className="error">{error}</p>}
          {report && <dl className="dependencies">
            {Object.entries(report.dependencies).map(([name, value]) => <div key={name}>
              <dt>{name === "database" ? "Paper storage" : "Local language model"}<span>{value.status === "ready" ? "Ready" : "Needs attention"}</span></dt>
              <dd>{value.detail}</dd>
            </div>)}
          </dl>}
          <p className="note">The application foundation is in place. Paper uploads, Q&A, and reproduction planning are coming next.</p>
        </section>
        <section className="roadmap" aria-label="Planned research workflows">
          <article><span className="step">01 / EXPLORE</span><h3>Understand your papers</h3><p>Ask questions and follow each answer back to its source.</p></article>
          <article><span className="step">02 / CONNECT</span><h3>Compare the evidence</h3><p>See where methods agree, differ, or leave questions open.</p></article>
          <article><span className="step">03 / PLAN</span><h3>Make reproduction actionable</h3><p>Turn reported methods and missing details into a reviewable plan.</p></article>
        </section>
      </main>
      <footer>Devinah <span>Evidence before assumptions.</span></footer>
    </div>
  );
}
