import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ErrorText, Loading } from "../../components/ui.tsx";
import { api } from "../../lib/http.ts";
import type { ModelSettings, Provider } from "../../types/api.ts";

type Draft = ModelSettings & { new_anthropic_key: string; new_openai_key: string };

const CHOICES: { id: Provider; name: string; description: string }[] = [
  { id: "none", name: "No language model", description: "Everything runs with Python NLP. Answers are passages quoted from the paper. Nothing leaves this computer." },
  { id: "ollama", name: "Ollama, on this computer", description: "Any model you have pulled into Ollama. Passages stay on this computer." },
  { id: "anthropic", name: "Claude, with your Anthropic API key", description: "Passages relevant to each request are sent to Anthropic." },
  { id: "openai", name: "ChatGPT, with your OpenAI API key", description: "Passages relevant to each request are sent to OpenAI." },
];

export function Settings({ username, onSaved, onSignOut }: {
  username: string; onSaved: (settings: ModelSettings) => void; onSignOut: () => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [models, setModels] = useState<Partial<Record<Provider, string[]>>>({});
  const [message, setMessage] = useState({ text: "", error: false });
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api<ModelSettings>("/api/settings/model")
      .then((settings) => setDraft({ ...settings, new_anthropic_key: "", new_openai_key: "" }))
      .catch((reason: unknown) => setMessage({ text: reason instanceof Error ? reason.message : "Could not load settings.", error: true }));
  }, []);

  if (!draft) return <div className="page"><Loading>Loading settings…</Loading>{message.error && <ErrorText message={message.text} />}</div>;

  const set = (change: Partial<Draft>) => setDraft({ ...draft, ...change });

  async function loadModels(provider: Provider) {
    if (!draft) return;
    setBusy(`models-${provider}`);
    setMessage({ text: "", error: false });
    const key = provider === "anthropic" ? draft.new_anthropic_key : provider === "openai" ? draft.new_openai_key : "";
    try {
      const result = await api<{ models: string[] }>("/api/settings/model/models", {
        method: "POST", json: { provider, api_key: key.trim() || null },
      });
      setModels({ ...models, [provider]: result.models });
      if (provider !== "none" && result.models.length && !result.models.includes(draft[`${provider}_model`] ?? "")) {
        set({ [`${provider}_model`]: "" });
      }
      setMessage({ text: result.models.length ? `Connected. ${result.models.length} models available.` : "Connected, but no models were listed.", error: false });
    } catch (reason) {
      setMessage({ text: reason instanceof Error ? reason.message : "Could not list models.", error: true });
    } finally {
      setBusy("");
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setBusy("save");
    setMessage({ text: "", error: false });
    try {
      const saved = await api<ModelSettings>("/api/settings/model", {
        method: "PUT",
        json: {
          provider: draft.provider,
          ollama_model: draft.ollama_model || null,
          anthropic_model: draft.anthropic_model || null,
          openai_model: draft.openai_model || null,
          anthropic_key: draft.new_anthropic_key.trim() || null,
          openai_key: draft.new_openai_key.trim() || null,
        },
      });
      setDraft({ ...saved, new_anthropic_key: "", new_openai_key: "" });
      onSaved(saved);
      setMessage({ text: "Saved.", error: false });
    } catch (reason) {
      setMessage({ text: reason instanceof Error ? reason.message : "Could not save.", error: true });
    } finally {
      setBusy("");
    }
  }

  async function forgetKey(provider: "anthropic" | "openai") {
    if (!draft) return;
    setBusy("save");
    try {
      const saved = await api<ModelSettings>(`/api/settings/model/keys/${provider}`, {
        method: "DELETE",
      });
      setDraft({ ...saved, new_anthropic_key: "", new_openai_key: "" });
      onSaved(saved);
      setMessage({ text: "Key removed.", error: false });
    } catch (reason) {
      setMessage({ text: reason instanceof Error ? reason.message : "Could not remove the key.", error: true });
    } finally {
      setBusy("");
    }
  }

  function modelField(provider: Provider, value: string | null, onChange: (value: string) => void, placeholder: string) {
    const options = models[provider];
    return <label>Model
      {options && options.length > 0
        ? <select required value={value ?? ""} onChange={(event) => onChange(event.target.value)}>
            {!value && <option value="">Choose a model</option>}
            {value && !options.includes(value) && <option value={value}>{value}</option>}
            {options.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        : <input type="text" required={provider !== "anthropic"} value={value ?? ""}
            placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />}
    </label>;
  }

  return <div className="page settings">
    <header className="page-head"><div><h1>Profile settings</h1><p className="sub">Signed in as {username}</p></div></header>
    <form onSubmit={save}>
      <h2>Language model</h2>
      <p className="lede">Optional. A model only writes prose over passages that Devinah has already found. Its citations
        are checked, and unsupported sentences are marked.</p>
      <fieldset disabled={!!busy} style={{ border: 0, padding: 0, margin: "16px 0 0" }}>
        <legend className="visually-hidden">Model provider</legend>
        {CHOICES.map((choice) => <div key={choice.id} className="choice">
          <input type="radio" id={`provider-${choice.id}`} name="provider" checked={draft.provider === choice.id}
            onChange={() => set({ provider: choice.id })} />
          <div>
            <label htmlFor={`provider-${choice.id}`} className="name">{choice.name}</label>
            <p className="desc">{choice.description}</p>
            {draft.provider === choice.id && choice.id === "ollama" && <div className="config">
              <p className="small muted">Ollama at <span className="mono">{draft.ollama_url}</span>. Pull a model first, e.g. <span className="mono">ollama pull qwen3:4b</span>.</p>
              {modelField("ollama", draft.ollama_model, (value) => set({ ollama_model: value }), "qwen3:4b")}
              <div><button type="button" onClick={() => void loadModels("ollama")} disabled={!!busy}>{busy === "models-ollama" ? "Checking…" : "List installed models"}</button></div>
            </div>}
            {draft.provider === choice.id && choice.id === "anthropic" && <div className="config">
              <label>API key {draft.anthropic_key && <span className="muted">(saved, ends {draft.anthropic_key})</span>}
                <input type="password" autoComplete="off" spellCheck={false} maxLength={400} value={draft.new_anthropic_key}
                  placeholder={draft.anthropic_key ? "Leave empty to keep the saved key" : "sk-ant-…"}
                  onChange={(event) => set({ new_anthropic_key: event.target.value })} />
              </label>
              {modelField("anthropic", draft.anthropic_model, (value) => set({ anthropic_model: value }), "claude-opus-5-5")}
              <div className="row">
                <button type="button" onClick={() => void loadModels("anthropic")} disabled={!!busy || (!draft.anthropic_key && !draft.new_anthropic_key)}>
                  {busy === "models-anthropic" ? "Checking…" : "Check key and list models"}</button>
                {draft.anthropic_key && <button type="button" className="link small" onClick={() => void forgetKey("anthropic")}>Remove saved key</button>}
              </div>
            </div>}
            {draft.provider === choice.id && choice.id === "openai" && <div className="config">
              <label>API key {draft.openai_key && <span className="muted">(saved, ends {draft.openai_key})</span>}
                <input type="password" autoComplete="off" spellCheck={false} maxLength={400} value={draft.new_openai_key}
                  placeholder={draft.openai_key ? "Leave empty to keep the saved key" : "sk-…"}
                  onChange={(event) => set({ new_openai_key: event.target.value })} />
              </label>
              {modelField("openai", draft.openai_model, (value) => set({ openai_model: value }), "Check the key to list models")}
              <div className="row">
                <button type="button" onClick={() => void loadModels("openai")} disabled={!!busy || (!draft.openai_key && !draft.new_openai_key)}>
                  {busy === "models-openai" ? "Checking…" : "Check key and list models"}</button>
                {draft.openai_key && <button type="button" className="link small" onClick={() => void forgetKey("openai")}>Remove saved key</button>}
              </div>
            </div>}
          </div>
        </div>)}
      </fieldset>
      <div className="row" style={{ marginTop: 16 }}>
        <button type="submit" className="primary" disabled={!!busy}>{busy === "save" ? "Saving…" : "Save"}</button>
        {message.text && <span className={message.error ? "error" : "muted"} role={message.error ? "alert" : "status"}>{message.text}</span>}
      </div>
      <p className="small muted" style={{ marginTop: 10 }}>Keys are encrypted on the server. Only the last four characters are shown after saving.</p>
    </form>

    <h2>What runs without a model</h2>
    <ol className="features">
      <li><span><b>Library search.</b><span>BM25 ranking with NLTK stemming. Author names and year ranges are read out of plain-language queries and matched with RapidFuzz.</span></span></li>
      <li><span><b>Topics.</b><span>An NMF topic model over TF-IDF, trained on your library; duplicates are detected and excluded from training.</span></span></li>
      <li><span><b>Related papers.</b><span>LSA similarity, plus citation links found by fuzzy-matching reference lists against your titles.</span></span></li>
      <li><span><b>Key sentences.</b><span>TextRank (NetworkX PageRank over sentence similarity), quoted with page numbers.</span></span></li>
      <li><span><b>Glossary.</b><span>Schwartz–Hearst abbreviation detection and spaCy-parsed definitions.</span></span></li>
    </ol>
    <p className="small muted" style={{ marginTop: 10 }}>Also: a small logistic-regression classifier routes each question to the right sections; YAKE extracts key phrases; reproducibility details are found with patterns and spaCy phrase matching; PyMuPDF keeps sections, tables and pages.</p>

    <p style={{ marginTop: 24 }}><button className="link" onClick={onSignOut}>Sign out</button></p>
  </div>;
}
