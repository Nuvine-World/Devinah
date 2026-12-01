import type { ChecklistItem, Flashcard } from "../types/api.ts";

export type Fragment = { text: string; hit: boolean };

/** Split text into fragments, marking whole-word prefix matches of the search terms. */
export function highlight(text: string, terms: string[]): Fragment[] {
  const words = terms.map((term) => term.trim()).filter((term) => term.length > 1);
  if (!words.length) return [{ text, hit: false }];
  const escaped = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(`\\b(${escaped.join("|")})\\w*`, "gi");
  const fragments: Fragment[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0;
    if (start > last) fragments.push({ text: text.slice(last, start), hit: false });
    fragments.push({ text: match[0], hit: true });
    last = start + match[0].length;
  }
  if (last < text.length) fragments.push({ text: text.slice(last), hit: false });
  return fragments;
}

const SOURCE_LABEL = { reported: "Reported by authors", suggested: "Suggested default (assumption)", user: "Added by you" };

export function checklistMarkdown(title: string, items: ChecklistItem[]): string {
  const lines = [`# Reproduction checklist — ${title}`, ""];
  const categories = [...new Set(items.map((item) => item.category))];
  for (const category of categories) {
    lines.push(`## ${category}`, "");
    for (const item of items.filter((entry) => entry.category === category)) {
      const page = item.page ? `, p. ${item.page}` : "";
      const value = item.value ? `: ${item.value}` : "";
      lines.push(`- [${item.done ? "x" : " "}] **${item.label}**${value} _(${SOURCE_LABEL[item.source]}${page})_`);
      if (item.note) lines.push(`  - ${item.note}`);
    }
    lines.push("");
  }
  return lines.join("\n");
}

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

/** Front,Back,Page rows; imports into Anki and most flashcard tools. */
export function flashcardsCsv(cards: Flashcard[]): string {
  const rows = [["Front", "Back", "Page"], ...cards.map((card) => [card.front, card.back, String(card.page)])];
  return rows.map((row) => row.map(csvCell).join(",")).join("\n");
}

export function download(filename: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function slug(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "paper";
}
