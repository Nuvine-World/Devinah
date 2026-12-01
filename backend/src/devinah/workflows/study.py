"""Reading workflows: ask, explain, summarize, compare, flashcards, audit review.

Each workflow gathers evidence with classical NLP first. A language model, when one is
configured, only writes prose over that evidence; its citations are then checked. If no
model is configured, or the model fails, the evidence itself is returned as the answer.
"""

import re

import httpx
from rapidfuzz import fuzz, process

from devinah.generation import grounding
from devinah.generation.providers import ModelChoice, ProviderError, complete
from devinah.nlp.glossary import build_glossary
from devinah.nlp.intent import HINTS, classify
from devinah.nlp.text import split_sentences, stem, stems, tokenize
from devinah.nlp.textrank import candidate_sentences, key_sentences
from devinah.retrieval.index import LibraryIndex
from devinah.workflows import reproducibility

_QUESTION_WORDS = {
    "paper",
    "papers",
    "author",
    "authors",
    "describe",
    "explain",
    "tell",
    "give",
    "list",
    "mention",
    "mentioned",
    "say",
    "says",
    "state",
    "stated",
    "report",
    "reported",
    "did",
    "does",
    "used",
    "use",
    "using",
    "kind",
    "type",
    "main",
    "exactly",
    "specific",
}


def glossary(index: LibraryIndex, key: str) -> list[dict]:
    return index.cached(key, "glossary", lambda: build_glossary(index.document(key)))


def summary_sentences(index: LibraryIndex, key: str) -> list[dict]:
    return index.cached(
        key, "summary", lambda: key_sentences(candidate_sentences(index.document(key)), 6)
    )


def audit(index: LibraryIndex, key: str) -> dict:
    return index.cached(key, "audit", lambda: reproducibility.audit(index.document(key)))


def _content_stems(question: str) -> list[str]:
    return [stem(word) for word in tokenize(question) if word not in _QUESTION_WORDS]


def retrieve(index: LibraryIndex, key: str, question: str, intent: str, limit: int = 6):
    query = _content_stems(question)
    extra, sections = HINTS.get(intent, (set(), ()))
    scored: dict[int, dict] = {}
    for passage in index.passages(key, query, limit=25):
        scored[passage["chunk"]] = {**passage, "rank": passage["score"]}
    if extra:
        for passage in index.passages(key, [stem(word) for word in extra], limit=25):
            entry = scored.setdefault(passage["chunk"], {**passage, "rank": 0.0})
            entry["rank"] += 0.35 * passage["score"]
    for entry in scored.values():
        if sections and any(name in (entry["section"] or "").casefold() for name in sections):
            entry["rank"] *= 1.25
    ranked = sorted(scored.values(), key=lambda entry: -entry["rank"])[:limit]
    return query, ranked


def _coverage(query: list[str], text: str) -> float:
    if not query:
        return 0.0
    return len(set(query) & set(stems(text))) / len(set(query))


def _public(passages: list[dict]) -> list[dict]:
    return [
        {"n": number, "page": p["page"], "section": p.get("section"), "text": p["text"]}
        for number, p in enumerate(passages, 1)
    ]


def _extractive(query: list[str], passages: list[dict], intent: str, count: int = 3) -> list[dict]:
    """Pick the passage sentences that best match the question (no model needed)."""
    extra = {stem(word) for word in HINTS.get(intent, (set(), ()))[0]}
    wanted = set(query) | extra
    candidates = []
    for number, passage in enumerate(passages[:4], 1):
        for position, sentence in enumerate(split_sentences(passage["text"])):
            words = set(stems(sentence))
            if len(sentence.split()) < 6 or not words:
                continue
            score = len(words & set(query)) * 2 + len(words & extra) - position * 0.01
            score += 0.5 / number
            if words & wanted:
                candidates.append((score, number, sentence))
    candidates.sort(key=lambda item: -item[0])
    chosen, seen = [], set()
    for _, number, sentence in candidates:
        if sentence in seen:
            continue
        seen.add(sentence)
        chosen.append({"text": sentence, "citations": [number], "support": "quoted"})
        if len(chosen) == count:
            break
    return chosen


async def ask(
    index: LibraryIndex,
    key: str,
    question: str,
    choice: ModelChoice | None,
    client: httpx.AsyncClient,
) -> dict:
    intent, confidence = classify(question)
    result = {
        "question": question,
        "intent": {"label": intent, "confidence": confidence},
        "status": "answered",
        "mode": "extractive",
        "model": None,
        "sentences": [],
        "passages": [],
        "notes": [],
    }
    query = _content_stems(question)
    if intent == "summary" and len(query) <= 2:
        passages = summary_sentences(index, key)
        result["passages"] = _public(passages)
        result["sentences"] = [
            {"text": p["text"], "citations": [n], "support": "quoted"}
            for n, p in enumerate(passages, 1)
        ]
        evidence = passages
    else:
        query, evidence = retrieve(index, key, question, intent)
        best = max((_coverage(query, passage["text"]) for passage in evidence[:3]), default=0.0)
        hinted = bool(HINTS.get(intent, (set(), ()))[0]) and confidence >= 0.5
        enough = bool(evidence) and (
            best >= 0.5
            or (len(query) >= 3 and best >= 0.34)
            or (hinted and best > 0)
            or (hinted and not query)
        )
        result["passages"] = _public(evidence)
        if not enough:
            result["status"] = "insufficient_evidence"
            result["notes"].append(
                "The extracted text has no passage that covers this question. "
                "Closest passages are listed for checking."
            )
            return result
        result["sentences"] = _extractive(query, evidence, intent)
        if not result["sentences"]:
            result["status"] = "insufficient_evidence"
            return result

    if choice and choice.enabled:
        try:
            text = await complete(
                choice,
                grounding.ANSWER_SYSTEM,
                grounding.answer_prompt(question, evidence),
                client,
            )
        except ProviderError as error:
            result["notes"].append(f"{error} Showing quoted passages instead.")
            return result
        result["mode"], result["model"] = "model", choice.label
        if grounding.is_insufficient(text):
            result["status"] = "insufficient_evidence"
            result["sentences"] = []
            result["notes"].append("The model found no support for an answer in these passages.")
            return result
        sentences, notes = grounding.check_sentences(text, evidence)
        result["sentences"] = sentences
        result["notes"].extend(notes)
    return result


async def explain(
    index: LibraryIndex,
    key: str,
    concept: str,
    choice: ModelChoice | None,
    client: httpx.AsyncClient,
) -> dict:
    entries = glossary(index, key)
    labels = []
    for position, entry in enumerate(entries):
        labels.append((entry["term"], position))
        if entry["expansion"]:
            labels.append((entry["expansion"], position))
    matches = process.extract(
        concept, [label for label, _ in labels], scorer=fuzz.WRatio, score_cutoff=88, limit=3
    )
    matched_entries = []
    for _, _, label_index in matches:
        entry = entries[labels[label_index][1]]
        if entry not in matched_entries:
            matched_entries.append(entry)

    query_text = " ".join([concept] + [e["expansion"] or "" for e in matched_entries])
    evidence = index.passages(key, stems(query_text), limit=4)
    for entry in matched_entries:
        if entry.get("definition"):
            definition = entry["definition"]
            evidence.insert(0, {**definition, "chunk": -1, "score": 0.0})
    # Keep distinct passages only.
    unique, seen = [], set()
    for passage in evidence:
        if passage["text"] not in seen:
            seen.add(passage["text"])
            unique.append(passage)
    evidence = unique[:5]

    result = {
        "concept": concept,
        "glossary": matched_entries,
        "passages": _public(evidence),
        "mode": "extractive",
        "model": None,
        "sentences": [],
        "background": None,
        "notes": [],
        "status": "found" if matched_entries or evidence else "not_found",
    }
    if evidence:
        result["sentences"] = _extractive(stems(query_text), evidence, "definition", count=2)
    if not (choice and choice.enabled):
        return result
    try:
        text = await complete(
            choice,
            grounding.EXPLAIN_SYSTEM,
            grounding.explain_prompt(concept, evidence),
            client,
            600,
        )
    except ProviderError as error:
        result["notes"].append(f"{error} Showing passages instead.")
        return result
    grounded, background = grounding.split_general(text)
    sentences, notes = grounding.check_sentences(grounded, evidence) if evidence else ([], [])
    result.update(mode="model", model=choice.label, sentences=sentences, background=background)
    result["notes"].extend(notes)
    if background:
        result["notes"].append("The general explanation is not from this paper.")
    return result


ASPECT_QUERIES = {
    "problem": "problem challenge address goal motivation task difficult",
    "method": "propose method approach architecture framework novel module",
    "data": "dataset benchmark train evaluate experiments data split",
    "results": "results outperforms improvement accuracy achieves performance state-of-the-art",
    "limitations": "limitation future work fail drawback however challenge remain",
}
# A cell must contain one of these stems, or it says "not stated" rather than guessing.
ASPECT_CORE = {
    "problem": {"problem", "challeng", "difficult", "goal", "task", "aim", "address", "need"},
    "method": {"propos", "framework", "architectur", "network", "model", "introduc", "design"},
    "data": {"dataset", "benchmark", "data", "train", "evalu", "split", "sampl", "scene"},
    "results": {"outperform", "improv", "achiev", "accuraci", "perform", "state-of-the-art"},
    "limitations": {"limit", "futur", "fail", "failur", "drawback", "weak", "shortcom", "cannot"},
}
ASPECT_SECTIONS = {
    "problem": ("abstract", "introduction"),
    "method": ("method", "approach", "architecture", "network", "model", "overview"),
    "data": ("experiment", "dataset", "data", "setup", "setting"),
    "results": ("result", "experiment", "evaluation", "abstract"),
    "limitations": ("conclusion", "discussion", "limitation", "future"),
}


_OTHER_WORK = re.compile(r"related work|background|literature|prior work|preliminar", re.I)


def _aspect_passages(index: LibraryIndex, key: str, aspect: str, query: str) -> list[dict]:
    hits = index.passages(key, stems(query), limit=8)
    # Related-work passages describe other papers, not this one.
    hits = [hit for hit in hits if not _OTHER_WORK.search(hit["section"] or "")] or hits
    for hit in hits:
        if any(name in (hit["section"] or "").casefold() for name in ASPECT_SECTIONS[aspect]):
            hit["score"] *= 1.4
    return sorted(hits, key=lambda hit: -hit["score"])[:2]


def _aspect_sentence(aspect: str, hits: list[dict]) -> dict | None:
    core = ASPECT_CORE[aspect]
    best = None
    for rank, hit in enumerate(hits):
        for position, sentence in enumerate(split_sentences(hit["text"])):
            words = set(stems(sentence))
            matches = len(words & core)
            if not matches or not 8 <= len(sentence.split()) <= 60:
                continue
            score = matches - 0.3 * rank - 0.02 * position
            if best is None or score > best[0]:
                best = (score, {"text": sentence, "page": hit["page"]})
    return best[1] if best else None


COMPARE_FIELDS = (
    "datasets",
    "metrics",
    "backbone",
    "optimizer",
    "learning_rate",
    "batch_size",
    "epochs",
)


async def compare(
    index: LibraryIndex, keys: list[str], choice: ModelChoice | None, client: httpx.AsyncClient
) -> dict:
    letters = "ABCDEF"
    papers = []
    for letter, key in zip(letters, keys, strict=False):
        document = index.document(key)
        # Evidence is gathered separately for each paper and each aspect.
        aspects, pool = {}, []
        for aspect, query in ASPECT_QUERIES.items():
            hits = _aspect_passages(index, key, aspect, query)
            cell = _aspect_sentence(aspect, hits)
            aspects[aspect] = {
                "text": cell["text"] if cell else None,
                "page": cell["page"] if cell else None,
                "citations": [],
                "support": "quoted" if cell else "none",
            }
            pool.extend(hit for hit in hits if hit["text"] not in {p["text"] for p in pool})
        audit_fields = {
            f["key"]: f for f in audit(index, key)["fields"] if f["key"] in COMPARE_FIELDS
        }
        papers.append(
            {
                "letter": letter,
                "id": key,
                "title": document["title"],
                "first_author": document["first_author"],
                "year": document["year"],
                "aspects": aspects,
                "settings": {
                    k: {
                        "value": f["value"],
                        "status": f["status"],
                        "page": f["evidence"][0]["page"] if f["evidence"] else None,
                    }
                    for k, f in audit_fields.items()
                },
                "passages": _public(pool[:10]),
                "_pool": pool[:10],
            }
        )
    result = {"papers": papers, "mode": "extractive", "model": None, "synthesis": [], "notes": []}
    if choice and choice.enabled:
        try:
            for paper in papers:
                text = await complete(
                    choice,
                    grounding.COMPARE_PAPER_SYSTEM,
                    f"Paper: {paper['title']}\n\nPassages:\n\n"
                    + grounding.format_passages(paper["_pool"]),
                    client,
                    800,
                )
                parsed = grounding.parse_aspects(text, paper["_pool"])
                for aspect, value in parsed.items():
                    if value["text"]:
                        first = value["citations"][0] if value["citations"] else None
                        page = paper["_pool"][first - 1]["page"] if first else None
                        paper["aspects"][aspect] = {**value, "page": page}
            statements = {p["letter"]: p["aspects"] for p in papers}
            titles = {p["letter"]: p["title"] for p in papers}
            text = await complete(
                choice,
                grounding.COMPARE_SYNTHESIS_SYSTEM,
                grounding.synthesis_prompt(statements, titles),
                client,
                700,
            )
            result["synthesis"] = _letter_sentences(text, set(titles))
            result["mode"], result["model"] = "model", choice.label
        except ProviderError as error:
            result["notes"].append(f"{error} Showing quoted evidence instead.")
    for paper in papers:
        paper.pop("_pool")
    return result


def _letter_sentences(text: str, letters: set[str]) -> list[dict]:
    sentences = []
    for sentence in split_sentences(" ".join(text.split())):
        cited = [letter for letter in re.findall(r"\[([A-F])\]", sentence) if letter in letters]
        clean = " ".join(re.sub(r"\[[A-F]\]", "", sentence).split()).replace(" .", ".")
        if clean:
            sentences.append(
                {
                    "text": clean,
                    "papers": list(dict.fromkeys(cited)),
                    "support": "supported" if cited else "uncited",
                }
            )
    return sentences


def nlp_flashcards(index: LibraryIndex, key: str, count: int) -> list[dict]:
    document = index.document(key)
    cards: list[dict] = []
    for field in audit(index, key)["fields"]:
        if field["status"] == "verified" and field["value"] and field["evidence"]:
            if field["category"] in {"Hyperparameters", "Training configuration", "Datasets"}:
                evidence = field["evidence"][0]
                cards.append(
                    {
                        "front": f"{field['label']}: what does the paper report?",
                        "back": field["value"],
                        "page": evidence["page"],
                        "quote": evidence["text"],
                        "kind": "setting",
                    }
                )
    for entry in glossary(index, key)[:20]:
        if entry["expansion"]:
            cards.append(
                {
                    "front": f"What does {entry['term']} stand for in this paper?",
                    "back": entry["expansion"],
                    "page": entry["page"],
                    "quote": None,
                    "kind": "abbreviation",
                }
            )
        if entry.get("definition"):
            definition = entry["definition"]
            cards.append(
                {
                    "front": f"How does the paper define “{entry['term']}”?",
                    "back": definition["text"],
                    "page": definition["page"],
                    "quote": definition["text"],
                    "kind": "definition",
                }
            )
    phrases = sorted(
        {p for p in document["keyphrases"] + document["author_keywords"] if len(p) > 3},
        key=len,
        reverse=True,
    )
    for sentence in summary_sentences(index, key):
        for phrase in phrases:
            pattern = re.compile(rf"\b{re.escape(phrase)}\b", re.I)
            if pattern.search(sentence["text"]):
                cards.append(
                    {
                        "front": pattern.sub("_____", sentence["text"], count=1),
                        "back": pattern.search(sentence["text"]).group(0),
                        "page": sentence["page"],
                        "quote": sentence["text"],
                        "kind": "cloze",
                    }
                )
                break
    # Interleave kinds so a short deck is not all one type.
    by_kind: dict[str, list[dict]] = {}
    for card in cards:
        by_kind.setdefault(card["kind"], []).append(card)
    mixed = []
    while any(by_kind.values()) and len(mixed) < count:
        for kind in list(by_kind):
            if by_kind[kind] and len(mixed) < count:
                mixed.append(by_kind[kind].pop(0))
    return mixed


async def flashcards(
    index: LibraryIndex, key: str, count: int, choice: ModelChoice | None, client: httpx.AsyncClient
) -> dict:
    result = {
        "cards": nlp_flashcards(index, key, count),
        "mode": "extractive",
        "model": None,
        "notes": [],
    }
    if not (choice and choice.enabled):
        return result
    document = index.document(key)
    passages = [
        {"page": s["page"], "section": s["section"], "text": s["text"]}
        for s in summary_sentences(index, key)
    ]
    if document.get("abstract"):
        passages.insert(
            0,
            {
                "page": document["abstract"]["page"],
                "section": "Abstract",
                "text": document["abstract"]["text"][:1500],
            },
        )
    for query in (
        "propose method architecture",
        "dataset experiments results",
        "limitation future",
    ):
        passages.extend(index.passages(key, stems(query), limit=2))
    unique, seen = [], set()
    for passage in passages:
        if passage["text"] not in seen:
            seen.add(passage["text"])
            unique.append(passage)
    try:
        text = await complete(
            choice,
            grounding.FLASHCARD_SYSTEM,
            grounding.flashcard_prompt(count, unique[:12]),
            client,
        )
    except ProviderError as error:
        result["notes"].append(f"{error} Showing NLP flashcards instead.")
        return result
    cards = grounding.parse_flashcards(text, unique[:12])
    if cards:
        result.update(cards=cards[:count], mode="model", model=choice.label)
    else:
        result["notes"].append("The model's cards had no valid sources. Showing NLP flashcards.")
    return result


async def review_audit(
    index: LibraryIndex, key: str, choice: ModelChoice, client: httpx.AsyncClient
) -> dict:
    """Let the model adjudicate status using only the snippets the rules found."""
    result = audit(index, key)
    fields_with_evidence = []
    snippet_map: dict[str, dict] = {}
    for field in result["fields"]:
        if not field["evidence"]:
            continue
        snippets = []
        for number, evidence in enumerate(field["evidence"], 1):
            snippet_id = f"{field['key']}-{number}"
            snippet_map[snippet_id] = evidence
            snippets.append((snippet_id, evidence))
        fields_with_evidence.append(
            {"key": field["key"], "label": field["label"], "snippets": snippets}
        )
    reviewed = {**result, "fields": [dict(field) for field in result["fields"]], "notes": []}
    if not fields_with_evidence:
        return reviewed
    try:
        text = await complete(
            choice,
            grounding.AUDIT_SYSTEM,
            grounding.audit_prompt(fields_with_evidence),
            client,
            2500,
        )
    except ProviderError as error:
        reviewed["notes"].append(f"{error} Showing rule-based labels.")
        return reviewed
    verdicts = grounding.parse_json_object(text)
    if not verdicts:
        reviewed["notes"].append(
            "The model's review was not valid JSON. Showing rule-based labels."
        )
        return reviewed
    statuses = {"verified", "ambiguous", "contradictory", "not_found"}
    for field in reviewed["fields"]:
        verdict = verdicts.get(field["key"])
        if not isinstance(verdict, dict) or verdict.get("status") not in statuses:
            continue
        ids = [i for i in verdict.get("evidence") or [] if isinstance(i, str) and i in snippet_map]
        status = verdict["status"]
        if status in {"verified", "contradictory"} and not ids:
            status = "ambiguous"  # A claim without evidence cannot be verified.
        value = verdict.get("value")
        field.update(
            status=status,
            value=str(value)[:200]
            if value
            else (field["value"] if status != "not_found" else None),
            note=str(verdict.get("note") or "")[:300],
            evidence=[snippet_map[i] for i in ids] or field["evidence"],
            reviewed_by=choice.label,
        )
    counts = {
        s: sum(1 for f in reviewed["fields"] if f["status"] == s)
        for s in ("verified", "ambiguous", "contradictory", "not_found")
    }
    reviewed["counts"] = counts
    return reviewed
