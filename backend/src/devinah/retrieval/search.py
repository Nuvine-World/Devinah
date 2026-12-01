"""Feature 1 - Library search: plain-language queries parsed into filters, ranked by BM25.

"lidar camera calibration by Geiger since 2012" becomes
  terms=[lidar, camera, calibration], author~Geiger, year>=2012.
Author names are matched fuzzily (RapidFuzz) against first authors in the library.
"""

import math
import re
from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz

from devinah.nlp.text import QUERY_FILLER, split_sentences, stem, stems, tokenize
from devinah.retrieval.index import LibraryIndex, filename_record

YEAR = r"((?:19|20)\d{2})"
_PATTERNS = [
    (re.compile(rf"\b{YEAR}\s*(?:-|–|to)\s*{YEAR}\b", re.I), "range"),
    (re.compile(rf"\b(?:since|from)\s+{YEAR}\b", re.I), "from"),
    (re.compile(rf"\b(?:after|post)\s+{YEAR}\b", re.I), "after"),
    (re.compile(rf"\b(?:before|pre|prior to)\s+{YEAR}\b", re.I), "before"),
    (re.compile(rf"\b(?:until|till|up to|through)\s+{YEAR}\b", re.I), "until"),
    (re.compile(rf"\b(?:in|year)\s+{YEAR}\b", re.I), "exact"),
]
_AUTHOR = re.compile(r"\b(?:author:\s*|by\s+)([^\s,;]+(?:\s+[A-Z][\w\-']+)?)", re.I)
SORTS = ("relevance", "matched", "author", "year", "title", "keyword")


@dataclass
class ParsedQuery:
    text: str
    terms: list[str] = field(default_factory=list)
    author: str | None = None
    year_from: int | None = None
    year_to: int | None = None

    def describe(self) -> dict:
        return {
            "terms": self.terms,
            "author": self.author,
            "year_from": self.year_from,
            "year_to": self.year_to,
        }


def parse_query(text: str, known_authors: list[str]) -> ParsedQuery:
    query = ParsedQuery(text=text)
    remaining = text
    for pattern, kind in _PATTERNS:
        match = pattern.search(remaining)
        if not match:
            continue
        first = int(match.group(1))
        if kind == "range":
            second = int(match.group(2))
            query.year_from, query.year_to = min(first, second), max(first, second)
        elif kind == "from":
            query.year_from = first
        elif kind == "after":
            query.year_from = first + 1
        elif kind == "before":
            query.year_to = first - 1
        elif kind == "until":
            query.year_to = first
        else:
            query.year_from = query.year_to = first
        remaining = remaining[: match.start()] + " " + remaining[match.end() :]

    match = _AUTHOR.search(remaining)
    if match:
        candidate = match.group(1).strip()
        surnames = {name.split(",")[0].casefold() for name in known_authors if name}
        # "fusion by attention" is not an author: only accept names in the library.
        if any(
            fuzz.ratio(part.casefold(), surname) >= 85
            for part in candidate.split()
            for surname in surnames
        ):
            query.author = candidate
            remaining = remaining[: match.start()] + " " + remaining[match.end() :]
        elif candidate.split()[0].casefold() in surnames:
            query.author = candidate.split()[0]
            remaining = remaining[: match.start()] + " " + remaining[match.end() :]

    query.terms = [word for word in tokenize(remaining) if word not in QUERY_FILLER]
    return query


_FUNCTION_WORDS = {
    "the",
    "a",
    "an",
    "of",
    "and",
    "or",
    "to",
    "in",
    "on",
    "for",
    "with",
    "is",
    "are",
    "was",
    "were",
    "be",
    "by",
    "that",
    "this",
    "we",
    "it",
    "as",
    "from",
    "which",
    "can",
    "our",
}


def _prose(text: str) -> bool:
    """Sentences, not table cells or figure labels: mostly words, with function words."""
    words = text.split()
    if not words:
        return False
    alphabetic = sum(word.isalpha() for word in words) / len(words)
    function = sum(word.casefold() in _FUNCTION_WORDS for word in words) / len(words)
    return alphabetic > 0.6 and function > 0.12


def _snippet(text: str, wanted: set[str], limit: int = 320) -> str:
    """The sentence that best matches the query, with the next one if there is room."""
    sentences = split_sentences(text)
    if not sentences:
        return text[:limit]
    # Real sentences beat runs of figure labels that merely repeat the keywords.
    scores = [
        len(wanted & set(stems(sentence))) * (1.0 if _prose(sentence) else 0.25)
        for sentence in sentences
    ]
    best = max(range(len(sentences)), key=lambda i: (scores[i], -i))
    snippet = sentences[best]
    if best + 1 < len(sentences) and len(snippet) + len(sentences[best + 1]) < limit:
        snippet = f"{snippet} {sentences[best + 1]}"
    if len(snippet) > limit:
        snippet = snippet[:limit].rsplit(" ", 1)[0] + " …"
    return ("… " if best > 0 else "") + snippet


def _author_matches(author: str | None, wanted: str) -> bool:
    if not author:
        return False
    surname = author.split(",")[0].casefold()
    full = author.casefold()
    return any(
        fuzz.ratio(part.casefold(), surname) >= 85 or part.casefold() in full.split()
        for part in wanted.split()
    )


def _row(index: LibraryIndex, key: str, path_name: str) -> dict:
    document = index.documents.get(key)
    parsed = document is not None
    if document is None:
        document = filename_record(index.library_dir / path_name)
    topic = index.corpus.topic_of(key) if index.corpus else None
    return {
        "id": key,
        "title": document["title"],
        "first_author": document["first_author"],
        "author_sort": document.get("author_sort"),
        "year": document["year"],
        "keyphrases": (document["author_keywords"] or document["keyphrases"])[:6],
        "topic": topic,
        "pages": document.get("page_count"),
        "parsed": parsed,
    }


def search_library(
    index: LibraryIndex, text: str, sort: str = "relevance", topic: int | None = None
) -> dict:
    files = index.files()
    rows = {key: _row(index, key, path.name) for key, path in files.items()}
    query = parse_query(text, [row["first_author"] for row in rows.values()])
    corpus = index.corpus

    selected = []
    for row in rows.values():
        if query.author and not _author_matches(row["first_author"], query.author):
            continue
        year = row["year"]
        if query.year_from and (year is None or year < query.year_from):
            continue
        if query.year_to and (year is None or year > query.year_to):
            continue
        if topic is not None and (row["topic"] or {}).get("id") != topic:
            continue
        selected.append(row)

    query_stems = [stem(term) for term in query.terms]
    if query_stems:
        paper_scores: dict[str, float] = {}
        chunk_best: dict[str, tuple[float, int]] = {}
        if corpus and corpus.about_bm25 and corpus.body_bm25:
            about = corpus.about_bm25.get_scores(query_stems)
            body = corpus.body_bm25.get_scores(query_stems)
            paper_scores = {
                paper: float(about[i] + 0.35 * body[i]) for i, paper in enumerate(corpus.ids)
            }
            if corpus.chunk_bm25:
                chunk_scores = corpus.chunk_bm25.get_scores(query_stems)
                for paper, (start, end) in corpus.chunk_range.items():
                    if end <= start:
                        continue
                    chunks = corpus.documents[paper]["chunks"]
                    order = np.argsort(chunk_scores[start:end])[::-1][:4]
                    # Prefer prose over table cells for the snippet shown to the reader.
                    best = next(
                        (int(i) for i in order if _prose(chunks[int(i)]["text"])), int(order[0])
                    )
                    chunk_best[paper] = (float(chunk_scores[start + best]), best)
        ranked = []
        for row in selected:
            document = index.documents.get(row["id"])
            about_stems = (corpus.about_stems.get(row["id"]) if corpus else None) or {
                stem(t) for t in tokenize(" ".join([row["title"], *row["keyphrases"]]))
            }
            # Keywords the paper is about (title, keywords, abstract), not just mentions.
            matched = [
                term
                for term, term_stem in zip(query.terms, query_stems, strict=True)
                if term_stem in about_stems
            ]
            score = paper_scores.get(row["id"], 0.0)
            if not paper_scores:
                # Not indexed yet: fall back to title words.
                score = float(len(set(query_stems) & about_stems))
            best = chunk_best.get(row["id"])
            evidence = None
            if best and best[0] > 0 and document:
                chunk = document["chunks"][best[1]]
                evidence = {
                    "page": chunk["page"],
                    "section": chunk["section"],
                    "text": _snippet(chunk["text"], set(query_stems)),
                }
                score += 0.2 * best[0]
            if score <= 0:
                continue
            ranked.append(
                {**row, "score": round(score, 3), "matched": matched, "evidence": evidence}
            )
        top = max((row["score"] for row in ranked), default=0)
        needed = 1 if len(query_stems) <= 2 else math.ceil(len(query_stems) / 2)
        for row in ranked:
            # A paper is "about" the query when its title, keywords or abstract cover at
            # least half the keywords. The rest only mention them; the interface hides
            # those by default.
            row["weak"] = len(row["matched"]) < needed and row["score"] < 0.6 * top
        selected = ranked
    else:
        selected = [
            {**row, "score": 0.0, "matched": [], "evidence": None, "weak": False}
            for row in selected
        ]

    def author_key(row):
        return (row["author_sort"] or "￿", row["year"] or 0, row["title"].casefold())

    if sort == "author":
        selected.sort(key=author_key)
    elif sort == "year":
        selected.sort(key=lambda row: (-(row["year"] or 0), author_key(row)))
    elif sort == "title":
        selected.sort(key=lambda row: row["title"].casefold())
    elif sort == "matched":
        # Papers about more of the query keywords first, then by first author.
        selected.sort(key=lambda row: (-len(row["matched"]), *author_key(row)))
    elif sort == "keyword":
        # Alphabetical by primary keyword (the first matched one when searching).
        def group(row):
            keyword = row["matched"][0] if row["matched"] else (row["keyphrases"] or ["￿"])[0]
            return (keyword.casefold(), *author_key(row))

        selected.sort(key=group)
    elif query_stems:
        selected.sort(key=lambda row: (-row["score"], *author_key(row)))
    else:
        selected.sort(key=author_key)

    for row in selected:
        row.pop("author_sort", None)
        twins = corpus.duplicates.get(row["id"]) if corpus else None
        row["duplicates"] = twins or []
    return {"papers": selected, "query": query.describe(), "index": index.status()}
