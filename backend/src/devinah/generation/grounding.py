"""Prompts that keep a model inside the evidence, and checks on what comes back.

Every answer must cite numbered passages. Citations are validated: unknown numbers are
dropped, and each sentence's wording is compared with its cited passages so unsupported
claims are visible to the reader rather than silently trusted.
"""

import json
import re

from devinah.nlp.text import split_sentences, stems

INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
_CITATION = re.compile(r"\[(\d{1,2}(?:\s*[,–-]\s*\d{1,2})*)\]")


def format_passages(passages: list[dict]) -> str:
    blocks = []
    for number, passage in enumerate(passages, 1):
        section = f" · {passage['section']}" if passage.get("section") else ""
        blocks.append(f"[{number}] (page {passage['page']}{section})\n{passage['text']}")
    return "\n\n".join(blocks)


ANSWER_SYSTEM = f"""You answer questions about a research paper using ONLY the numbered
passages given.
Rules:
- Every sentence that states a fact must end with the passage numbers that support it,
  e.g. [2] or [1][3].
- Do not use outside knowledge. Do not guess numbers, names, or settings.
- If the passages do not contain the answer, reply with exactly {INSUFFICIENT} and nothing else.
- If they answer only part of the question, answer that part and say plainly what is not stated.
- Be concise: at most 6 sentences. Plain prose, no headings, no bullet lists."""


def answer_prompt(question: str, passages: list[dict]) -> str:
    return f"Passages:\n\n{format_passages(passages)}\n\nQuestion: {question}"


def _citations(fragment: str, limit: int) -> list[int]:
    numbers: list[int] = []
    for group in _CITATION.findall(fragment):
        for part in re.split(r"\s*,\s*", group):
            if re.search(r"[–-]", part):
                start, end = (int(x) for x in re.split(r"\s*[–-]\s*", part))
                numbers.extend(range(start, end + 1))
            else:
                numbers.append(int(part))
    return [n for n in dict.fromkeys(numbers) if 1 <= n <= limit]


def check_sentences(text: str, passages: list[dict]) -> tuple[list[dict], list[str]]:
    """Split model text into sentences with validated citations and a support label."""
    notes: list[str] = []
    # Move citations that trail the full stop back inside the sentence: "x. [2]" -> "x [2].".
    text = re.sub(r"([.!?])\s*((?:\[\d[^\]]*\]\s*)+)", r" \2\1 ", text)
    invalid = {
        int(n)
        for group in _CITATION.findall(text)
        for n in re.findall(r"\d+", group)
        if not 1 <= int(n) <= len(passages)
    }
    if invalid:
        notes.append(f"Removed citations to passages that do not exist: {sorted(invalid)}.")
    sentences = []
    for sentence in split_sentences(" ".join(text.split())):
        cited = _citations(sentence, len(passages))
        clean = " ".join(_CITATION.sub("", sentence).split()).replace(" .", ".")
        if not clean:
            continue
        words = set(stems(clean))
        if not cited:
            support = "uncited"
        else:
            evidence = set(stems(" ".join(passages[n - 1]["text"] for n in cited)))
            ratio = len(words & evidence) / len(words) if words else 1.0
            support = "supported" if ratio >= 0.4 else "weak"
        sentences.append({"text": clean, "citations": cited, "support": support})
    uncited = sum(1 for s in sentences if s["support"] == "uncited")
    weak = sum(1 for s in sentences if s["support"] == "weak")
    if uncited:
        notes.append(f"{uncited} sentence(s) have no citation; treat them as unverified.")
    if weak:
        notes.append(f"{weak} sentence(s) share few words with the cited passage; check them.")
    return sentences, notes


def is_insufficient(text: str) -> bool:
    return INSUFFICIENT in text.upper().replace(" ", "_") and len(text) < 200


EXPLAIN_SYSTEM = """You explain a technical concept to a reader of a specific research paper.
Write 2-4 short sentences in plain language.
First use the numbered passages, citing them like [2] after each sentence that uses them.
If the passages do not define the concept, add ONE final line that starts with
"GENERAL:" giving a brief textbook explanation. That line must not cite passages.
Never present general knowledge as if the paper said it."""


def explain_prompt(concept: str, passages: list[dict]) -> str:
    return f"Passages:\n\n{format_passages(passages)}\n\nConcept to explain: {concept}"


def split_general(text: str) -> tuple[str, str | None]:
    match = re.search(r"(?im)^\s*GENERAL:\s*(.+)$", text)
    if not match:
        return text, None
    return (text[: match.start()] + text[match.end() :]).strip(), match.group(1).strip()


ASPECTS = ("problem", "method", "data", "results", "limitations")
COMPARE_PAPER_SYSTEM = """You extract facts from ONE research paper using only the numbered
passages.
For each line below write one sentence, ending with the passage numbers that support it.
If the passages do not say, write NOT STATED. Use exactly this format:
PROBLEM: ...
METHOD: ...
DATA: ...
RESULTS: ...
LIMITATIONS: ..."""


def parse_aspects(text: str, passages: list[dict]) -> dict[str, dict]:
    result = {}
    for aspect in ASPECTS:
        match = re.search(rf"(?im)^\s*\**{aspect}\**\s*:\s*(.+)$", text)
        if not match or "NOT STATED" in match.group(1).upper():
            result[aspect] = {"text": None, "citations": [], "support": "none"}
            continue
        sentences, _ = check_sentences(match.group(1), passages)
        if not sentences:
            result[aspect] = {"text": None, "citations": [], "support": "none"}
            continue
        citations = sorted({n for s in sentences for n in s["citations"]})
        support = "supported" if all(s["support"] == "supported" for s in sentences) else "weak"
        text_value = " ".join(s["text"] for s in sentences)
        result[aspect] = {"text": text_value, "citations": citations, "support": support}
    return result


COMPARE_SYNTHESIS_SYSTEM = """You compare research papers using ONLY the per-paper statements given.
Each paper has a letter. Refer to papers by letter in square brackets, e.g. [A] or [A][C].
Write 3-6 sentences on the most important similarities and differences.
Do not add facts that are not in the statements. Plain prose, no lists."""


def synthesis_prompt(statements: dict[str, dict[str, dict]], titles: dict[str, str]) -> str:
    blocks = []
    for letter, aspects in statements.items():
        lines = [f"Paper [{letter}]: {titles[letter]}"]
        for aspect in ASPECTS:
            value = aspects.get(aspect, {}).get("text") or "not stated"
            lines.append(f"- {aspect}: {value}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


FLASHCARD_SYSTEM = """You write study flashcards from a research paper using ONLY the numbered
passages.
Each card tests one fact, definition, or design choice stated in a passage.
Use exactly this format for each card, with a blank line between cards:
Q: question
A: short answer (one or two sentences)
SOURCE: [passage number]"""


def flashcard_prompt(count: int, passages: list[dict]) -> str:
    return f"Write {count} flashcards.\n\nPassages:\n\n{format_passages(passages)}"


def parse_flashcards(text: str, passages: list[dict]) -> list[dict]:
    cards = []
    pattern = re.compile(
        r"Q:\s*(?P<q>.+?)\s*\n\s*A:\s*(?P<a>.+?)\s*\n\s*SOURCE:\s*(?P<s>[^\n]+)", re.DOTALL
    )
    for match in pattern.finditer(text):
        sources = _citations(match["s"], len(passages)) or [
            int(n) for n in re.findall(r"\d+", match["s"]) if 1 <= int(n) <= len(passages)
        ]
        if not sources:
            continue  # A card without a valid source is not grounded; drop it.
        passage = passages[sources[0] - 1]
        cards.append(
            {
                "front": " ".join(match["q"].split()),
                "back": " ".join(match["a"].split()),
                "page": passage["page"],
                "quote": passage["text"][:300],
                "kind": "model",
            }
        )
    return cards


AUDIT_SYSTEM = """You check reproducibility details extracted from a research paper.
For each field you get candidate snippets with ids. Using ONLY those snippets decide:
- value: the setting the authors report for THIS paper's own experiments (short), or null
- status: "verified" (clearly stated once or consistently), "ambiguous" (vague, deferred to
  another paper, or unclear which setting applies), "contradictory" (the paper states
  incompatible values for the same setting), or "not_found" (snippets do not state it)
- evidence: list of snippet ids supporting the value
- note: one short sentence explaining ambiguity or contradiction, else ""
Reply with a JSON object mapping field keys to {"value", "status", "evidence", "note"}.
Reply with JSON only."""


def audit_prompt(fields: list[dict]) -> str:
    lines = []
    for field in fields:
        lines.append(f"FIELD {field['key']} ({field['label']}):")
        for snippet_id, snippet in field["snippets"]:
            lines.append(f"  [{snippet_id}] (p. {snippet['page']}) {snippet['text']}")
    return "\n".join(lines)


def parse_json_object(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        value = json.loads(match.group())
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
