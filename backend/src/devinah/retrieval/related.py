"""Feature 3 - Related papers: LSA similarity plus citation links found inside the library.

LSA is a TruncatedSVD of the TF-IDF matrix, trained on this library. Citation links match
each paper's reference entries against the other papers' titles with RapidFuzz.
"""

import re

import numpy as np
from rapidfuzz import fuzz, process


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def link_citations(ids: list[str], documents: dict[str, dict]) -> dict[str, list[str]]:
    """Map each paper id to the ids of library papers it cites."""
    targets = [
        (paper_id, _normalize(documents[paper_id]["title"]))
        for paper_id in ids
        if len(documents[paper_id]["title"].split()) >= 3
        and len(documents[paper_id]["title"]) >= 20
    ]
    if not targets:
        return {}
    titles = [title for _, title in targets]
    cites: dict[str, list[str]] = {}
    for paper_id in ids:
        references = [_normalize(entry) for entry in documents[paper_id]["references"]]
        if not references:
            continue
        scores = process.cdist(
            references, titles, scorer=fuzz.partial_ratio, score_cutoff=92, workers=-1
        )
        found: set[str] = set()
        for row, column in zip(*np.nonzero(scores), strict=True):
            target_id = targets[column][0]
            if target_id == paper_id or target_id in found:
                continue
            year = documents[target_id].get("year")
            reference_years = {int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", references[row])}
            if year and reference_years and all(abs(y - year) > 1 for y in reference_years):
                continue
            found.add(target_id)
        if found:
            cites[paper_id] = sorted(found)
    return cites


def similar(
    index: int, vectors: np.ndarray, limit: int = 6, minimum: float = 0.15
) -> list[tuple[int, float]]:
    scores = vectors @ vectors[index]
    order = np.argsort(scores)[::-1]
    return [
        (int(other), float(scores[other]))
        for other in order
        if other != index and scores[other] >= minimum
    ][:limit]


def shared_terms(row_a, row_b, names: np.ndarray, limit: int = 4) -> list[str]:
    overlap = row_a.minimum(row_b).toarray().ravel()
    terms: list[str] = []
    for position in np.argsort(overlap)[::-1]:
        if overlap[position] <= 0:
            break
        term = str(names[position])
        if any(term in kept or kept in term for kept in terms):
            continue
        terms.append(term)
        if len(terms) == limit:
            break
    return terms
