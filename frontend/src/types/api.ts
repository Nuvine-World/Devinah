export type IndexStatus = { state: "idle" | "indexing" | "ready" | "error"; done: number; total: number; failed: number };

export type Evidence = { page: number; section: string | null; text: string };

export type Topic = { id: number; terms: string[]; weight?: number };

export type PaperRow = {
  id: string;
  title: string;
  first_author: string | null;
  year: number | null;
  keyphrases: string[];
  topic: Topic | null;
  pages: number | null;
  parsed: boolean;
  score: number;
  matched: string[];
  evidence: Evidence | null;
  weak: boolean;
  duplicates: string[];
};

export type ParsedQuery = { terms: string[]; author: string | null; year_from: number | null; year_to: number | null };

export type LibraryResult = { papers: PaperRow[]; query: ParsedQuery; index: IndexStatus };

export type Brief = { id: string; title: string; first_author: string | null; year: number | null };

export type Section = { title: string; level: number; page: number };
export type Caption = { kind: "figure" | "table"; label: string; page: number; text: string };

export type PaperDetail = Brief & {
  filename: string;
  title_source: "pdf" | "metadata" | "filename";
  byline: string;
  pages: number;
  words: number;
  metadata: Record<string, string>;
  abstract: { page: number; text: string } | null;
  author_keywords: string[];
  keyphrases: string[];
  sections: Section[];
  captions: Caption[];
  references: string[];
  topic: Topic | null;
  duplicates: Brief[];
};

export type Support = "supported" | "weak" | "uncited" | "quoted";
export type Sentence = { text: string; citations: number[]; support: Support };
export type Passage = { n: number; page: number; section: string | null; text: string };

export type AskResult = {
  question: string;
  intent: { label: string; confidence: number };
  status: "answered" | "insufficient_evidence";
  mode: "extractive" | "model";
  model: string | null;
  sentences: Sentence[];
  passages: Passage[];
  notes: string[];
};

export type GlossaryEntry = {
  term: string;
  expansion: string | null;
  definition: Evidence | null;
  page: number;
  section: string | null;
  mentions: number;
};

export type ExplainResult = {
  concept: string;
  glossary: GlossaryEntry[];
  passages: Passage[];
  mode: "extractive" | "model";
  model: string | null;
  sentences: Sentence[];
  background: string | null;
  notes: string[];
  status: "found" | "not_found";
};

export type KeySentence = Evidence & { score?: number };
export type SummaryResult = { abstract: { page: number; text: string } | null; key_sentences: KeySentence[] };

export type Flashcard = {
  front: string;
  back: string;
  page: number;
  quote: string | null;
  kind: "setting" | "abbreviation" | "definition" | "cloze" | "model";
};
export type FlashcardResult = { cards: Flashcard[]; mode: "extractive" | "model"; model: string | null; notes: string[] };

export type AuditStatus = "verified" | "ambiguous" | "contradictory" | "not_found";
export type AuditField = {
  key: string;
  category: string;
  label: string;
  status: AuditStatus;
  value: string | null;
  values: string[];
  evidence: Evidence[];
  note: string;
  default: string;
  reviewed_by: string;
};
export type AuditResult = {
  survey: boolean;
  fields: AuditField[];
  counts: Record<AuditStatus, number>;
  notes: string[];
};

export type ChecklistItem = {
  id: string;
  category: string;
  label: string;
  value: string;
  source: "reported" | "suggested" | "user";
  status: AuditStatus | "user";
  page: number | null;
  done: boolean;
  note: string;
};
export type Checklist = { items: ChecklistItem[]; saved_at: string | null };

export type RelatedResult = {
  similar: (Brief & { score: number; shared: string[] })[];
  cites: Brief[];
  cited_by: Brief[];
  pending: boolean;
};

export type Table = { page: number; caption: string | null; rows: string[][] };

export type AspectCell = { text: string | null; page: number | null; citations: number[]; support: string };
export type ComparePaper = Brief & {
  letter: string;
  aspects: Record<"problem" | "method" | "data" | "results" | "limitations", AspectCell>;
  settings: Record<string, { value: string | null; status: AuditStatus; page: number | null }>;
  passages: Passage[];
};
export type CompareResult = {
  papers: ComparePaper[];
  mode: "extractive" | "model";
  model: string | null;
  synthesis: { text: string; papers: string[]; support: string }[];
  notes: string[];
};

export type TopicGroup = { id: number; terms: string[]; papers: (Brief & { weight: number })[] };
export type TopicsResult = { topics: TopicGroup[]; unassigned: number; index: IndexStatus };

export type Provider = "none" | "ollama" | "anthropic" | "openai";
export type ModelSettings = {
  provider: Provider;
  ollama_model: string | null;
  anthropic_model: string | null;
  openai_model: string | null;
  anthropic_key: string | null;
  openai_key: string | null;
  ollama_url: string;
};

export type Session = { user: { username: string } | null; allow_waitlist: boolean };
