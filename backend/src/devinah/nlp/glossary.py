"""Feature 5 - Glossary: abbreviations and definitions mined from the paper itself.

Abbreviations use the Schwartz-Hearst algorithm (PSB 2003). Definitions are sentences
shaped like "X is a/an/the ..." whose subject spaCy identifies as a noun phrase.
"""

import re
from collections import Counter
from functools import lru_cache

from devinah.nlp.text import STOP_WORDS, split_sentences

_PARENTHESIS = re.compile(r"\(([^()]{1,15})\)")
_DEFINITION_CUE = re.compile(
    r"\b(?:is|are)\s+(?:defined as\s+)?(?:an?|the)\s+|\brefers? to\b|\bdenotes?\b|"
    r"\bis (?:a|an) (?:type|kind|form|class|family) of\b|\bis defined as\b",
    re.I,
)


def _valid_short_form(short: str) -> bool:
    short = short.strip()
    return (
        2 <= len(short) <= 10
        and len(short.split()) <= 2
        and short[0].isalnum()
        and "," not in short
        and any(char.isupper() for char in short)
        and sum(char.isalpha() for char in short) >= 2
        and not re.fullmatch(r"[IVX]+|\d+[a-z]?|[A-Z]\d*|Fig\.?.*|Eq\.?.*|e\.g\.|i\.e\.", short)
    )


def _best_long_form(short: str, candidate: str) -> str | None:
    """Schwartz-Hearst: match short-form characters right-to-left inside the candidate."""
    short_index = len(short) - 1
    long_index = len(candidate) - 1
    while short_index >= 0:
        char = short[short_index].casefold()
        if not char.isalnum():
            short_index -= 1
            continue
        while (long_index >= 0 and candidate[long_index].casefold() != char) or (
            short_index == 0 and long_index > 0 and candidate[long_index - 1].isalnum()
        ):
            long_index -= 1
        if long_index < 0:
            return None
        long_index -= 1
        short_index -= 1
    start = candidate.rfind(" ", 0, long_index + 1) + 1
    return candidate[start:].strip()


def abbreviations(text: str) -> list[tuple[str, str]]:
    pairs = []
    for match in _PARENTHESIS.finditer(text):
        short = match.group(1).strip()
        if not _valid_short_form(short):
            continue
        before = text[: match.start()].rstrip()
        words = before.split()
        window = min(len(short) + 5, len(short) * 2)
        candidate = " ".join(words[-window:])
        # Stop at clause punctuation so we do not reach into the previous phrase.
        candidate = re.split(r"[;:.!?]\s", candidate)[-1]
        long_form = _best_long_form(short, candidate)
        if (
            not long_form
            or len(long_form) <= len(short)
            or long_form.casefold() == short.casefold()
        ):
            continue
        long_words = long_form.split()
        if len(long_words) > window or long_words[0].casefold() in STOP_WORDS:
            continue
        if not long_form[0].isalnum() or short.casefold() in long_form.casefold().split():
            continue
        pairs.append((short, long_form.strip(" ,")))
    return pairs


@lru_cache(maxsize=1)
def _nlp():
    import spacy

    return spacy.load("en_core_web_sm", disable=["ner", "lemmatizer"])


_GENERIC_HEADS = {
    "key",
    "main",
    "final",
    "first",
    "second",
    "last",
    "other",
    "overall",
    "proposed",
    "previous",
    "following",
    "remaining",
    "total",
    "same",
    "different",
    "several",
    "many",
    "most",
    "each",
    "both",
    "only",
    "this",
    "our",
    "their",
    "its",
    "such",
    "next",
    "goal",
    "aim",
    "contribution",
    "result",
    "results",
    "difference",
    "advantage",
    "reason",
    "idea",
}


_EVALUATIVE = re.compile(
    r"(?:is|are) (?:also |still |thus |therefore )?(?:the (?:best|first|most|main|key|only)|"
    r"one of|an? (?:important|key|crucial|critical|major|significant|essential|promising|"
    r"popular|common|challenging|difficult|active|fundamental))"
)


def definition_subject(sentence: str) -> str | None:
    """Use spaCy's parse to find the noun phrase a definitional sentence defines.

    The subject must open the sentence ("A pillar is a ...") and must not be a generic
    phrase such as "The main components" or "The key design".
    """
    document = _nlp()(sentence)
    for token in document:
        if token.dep_ == "ROOT" and token.lemma_ in {"be", "refer", "denote"}:
            for chunk in document.noun_chunks:
                if chunk.root.dep_ not in {"nsubj", "nsubjpass"} or chunk.root.head != token:
                    continue
                if chunk.start > 1:
                    return None
                predicate = document[chunk.end : chunk.end + 4].text.casefold()
                # "X is the best ..." or "X is an important aspect ..." evaluates, not defines.
                if _EVALUATIVE.match(predicate):
                    return None
                words = [w for w in chunk if w.dep_ != "det" and w.pos_ != "PRON"]
                term = " ".join(w.text for w in words).strip()
                if not (1 <= len(term.split()) <= 5 and len(term) >= 3):
                    return None
                if term.split()[0].casefold() in _GENERIC_HEADS:
                    return None
                after = document[chunk.end : chunk.end + 2].text.casefold()
                # A bare common noun ("points") needs the clearest pattern: "X is a/an ...".
                if term.islower() and " " not in term and not re.match(r"(is|are) an?\b", after):
                    return None
                return term
    return None


def build_glossary(document: dict, limit: int = 80) -> list[dict]:
    entries: dict[str, dict] = {}
    full_text = " ".join(chunk["text"] for chunk in document["chunks"])
    counts = Counter(re.findall(r"[A-Za-z][A-Za-z0-9\-]+", full_text))

    sources = []
    if document.get("abstract"):
        sources.append((document["abstract"]["page"], "Abstract", document["abstract"]["text"]))
    sources += [(chunk["page"], chunk["section"], chunk["text"]) for chunk in document["chunks"]]

    definition_candidates = []
    for page, section, text in sources:
        for short, long_form in abbreviations(text):
            key = short.casefold()
            if key not in entries:
                entries[key] = {
                    "term": short,
                    "expansion": long_form,
                    "definition": None,
                    "page": page,
                    "section": section,
                    "mentions": counts.get(short, 0),
                }
        for sentence in split_sentences(text):
            if 8 <= len(sentence.split()) <= 45 and _DEFINITION_CUE.search(sentence):
                if not re.match(r"(?i)(this|that|it|these|they|we|our|there|which)\b", sentence):
                    definition_candidates.append((page, section, sentence))

    for page, section, sentence in definition_candidates[:150]:
        term = definition_subject(sentence)
        if not term or term.casefold() in STOP_WORDS:
            continue
        key = term.casefold()
        if key in entries and entries[key]["definition"]:
            continue
        expansion_key = next(
            (k for k, e in entries.items() if (e["expansion"] or "").casefold() == key), None
        )
        target = entries.get(key) or (entries.get(expansion_key) if expansion_key else None)
        if target:
            target["definition"] = {"text": sentence, "page": page, "section": section}
        else:
            entries[key] = {
                "term": term,
                "expansion": None,
                "definition": {"text": sentence, "page": page, "section": section},
                "page": page,
                "section": section,
                "mentions": full_text.casefold().count(key),
            }
    ranked = sorted(entries.values(), key=lambda e: (-e["mentions"], e["term"].casefold()))
    return ranked[:limit]
