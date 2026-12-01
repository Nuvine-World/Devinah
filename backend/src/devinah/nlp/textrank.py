"""Feature 4 - Key sentences: TextRank over a sentence-similarity graph (NetworkX PageRank).

Every selected sentence is a verbatim quote with its page, so the summary is grounded.
"""

import re

import networkx as nx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from devinah.nlp.text import STOP_WORDS, split_sentences

_LEAD_SECTIONS = re.compile(r"abstract|introduction|conclusion|summary|contribution", re.I)


def candidate_sentences(document: dict, limit: int = 450) -> list[dict]:
    items: list[dict] = []
    if document.get("abstract"):
        abstract = document["abstract"]
        for sentence in split_sentences(abstract["text"]):
            items.append({"text": sentence, "page": abstract["page"], "section": "Abstract"})
    for chunk in document["chunks"]:
        if chunk["section"] == "Abstract":
            continue
        for sentence in split_sentences(chunk["text"]):
            items.append({"text": sentence, "page": chunk["page"], "section": chunk["section"]})
    usable = []
    seen = set()
    # Caption text is also in the page text; a caption is not a key sentence.
    captions = " ".join(caption["text"] for caption in document.get("captions", []))
    for item in items:
        words = item["text"].split()
        letters = sum(char.isalpha() for char in item["text"])
        if (
            8 <= len(words) <= 60
            and letters / max(len(item["text"]), 1) > 0.7
            and not re.match(r"(?i)(fig(ure)?|table)\s*\d", item["text"])
            and item["text"] not in captions
            and item["text"] not in seen
        ):
            seen.add(item["text"])
            usable.append(item)
    return usable[:limit]


def key_sentences(items: list[dict], count: int = 6) -> list[dict]:
    if not items:
        return []
    if len(items) <= count:
        return items
    vectors = TfidfVectorizer(stop_words=list(STOP_WORDS), sublinear_tf=True).fit_transform(
        [item["text"] for item in items]
    )
    similarity = cosine_similarity(vectors)
    np.fill_diagonal(similarity, 0)
    similarity[similarity < 0.05] = 0
    graph = nx.from_numpy_array(similarity)
    # Lead sections get a small prior; PageRank decides the rest.
    personalization = {
        index: 1.5 if _LEAD_SECTIONS.search(item["section"] or "") else 1.0
        for index, item in enumerate(items)
    }
    try:
        scores = nx.pagerank(graph, weight="weight", personalization=personalization)
    except nx.PowerIterationFailedConvergence:
        scores = {index: 1.0 for index in range(len(items))}
    connected = similarity.sum(axis=1) > 0
    chosen: list[int] = []
    for index in sorted(scores, key=scores.get, reverse=True):
        # A sentence unrelated to every other sentence is off-topic, however it ranks.
        if not connected[index]:
            continue
        # Maximal marginal relevance: skip near-duplicates of what is already chosen.
        if any(similarity[index, other] > 0.45 for other in chosen):
            continue
        chosen.append(index)
        if len(chosen) == count:
            break
    return [{**items[index], "score": round(scores[index], 5)} for index in sorted(chosen)]
