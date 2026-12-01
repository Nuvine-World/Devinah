import { useState } from "react";
import { ErrorText, ModelToggle, Notes, PageRef } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import { download, flashcardsCsv, slug } from "../../lib/text.ts";
import type { FlashcardResult } from "../../types/api.ts";
import type { PanelProps } from "./PaperView.tsx";

const KIND: Record<string, string> = {
  setting: "Reported setting", abbreviation: "Abbreviation", definition: "Definition", cloze: "Fill in the blank", model: "Question",
};

export function FlashcardsPanel({ id, paper, model, onPage }: PanelProps) {
  const [count, setCount] = useState(10);
  const [useModel, setUseModel] = useState(true);
  const [deck, setDeck] = useState<FlashcardResult | null>(null);
  const [open, setOpen] = useState<number[]>([]);
  const [state, setState] = useState({ busy: false, error: "" });

  async function generate() {
    setState({ busy: true, error: "" });
    try {
      setDeck(await api<FlashcardResult>(`/api/papers/${id}/flashcards`, { method: "POST", json: { count, use_model: useModel } }));
      setOpen([]);
      setState({ busy: false, error: "" });
    } catch (reason) {
      setState({ busy: false, error: reason instanceof Error ? reason.message : "Could not make cards." });
    }
  }

  return <>
    <h2>Flashcards</h2>
    <p className="small muted" style={{ marginTop: 4 }}>
      Every card comes from a passage and shows its page. Without a model, cards are built from reported settings,
      abbreviations, definitions and key sentences.
    </p>
    <div className="row" style={{ marginTop: 12 }}>
      <label className="small">Cards{" "}
        <select value={count} onChange={(event) => setCount(Number(event.target.value))} style={{ width: "auto" }}>
          {[5, 10, 15, 20].map((value) => <option key={value}>{value}</option>)}
        </select>
      </label>
      <button className="primary" onClick={() => void generate()} disabled={state.busy}>{state.busy ? "Making cards…" : deck ? "Make new cards" : "Make cards"}</button>
      {deck && deck.cards.length > 0 && <button onClick={() => download(`${slug(paper.title)}-flashcards.csv`, flashcardsCsv(deck.cards), "text/csv")}>Export CSV</button>}
    </div>
    <div style={{ marginTop: 8 }}><ModelToggle model={model} value={useModel} onChange={setUseModel} /></div>
    <ErrorText message={state.error} />
    {deck && <>
      <p className="how small muted" style={{ marginTop: 12 }}>{deck.mode === "model" ? `Written by ${deck.model}; sources checked` : "Built with NLP from the paper"}</p>
      <Notes notes={deck.notes} />
      {deck.cards.length === 0 && <p className="note">Not enough material for cards in this paper’s extracted text.</p>}
      <div className="cards">
        {deck.cards.map((card, index) => {
          const shown = open.includes(index);
          return <article key={index} className="card">
            <p className="front">{card.front}</p>
            {shown && <div className="back">{card.back}
              {card.quote && card.quote !== card.back && <p className="small muted" style={{ marginTop: 6 }}>“{card.quote}”</p>}
            </div>}
            <div className="foot">
              <span>{KIND[card.kind] ?? card.kind} · <PageRef page={card.page} onPage={onPage} /></span>
              <button className="link" onClick={() => setOpen(shown ? open.filter((value) => value !== index) : [...open, index])}>
                {shown ? "Hide answer" : "Show answer"}
              </button>
            </div>
          </article>;
        })}
      </div>
    </>}
  </>;
}
