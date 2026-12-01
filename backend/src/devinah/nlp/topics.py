"""Feature 2 - Topic map: an NMF topic model trained on the library's TF-IDF matrix."""

import math

import numpy as np
from scipy.sparse import spmatrix
from sklearn.decomposition import NMF


def topic_count(documents: int) -> int:
    return max(2, min(14, round(math.sqrt(documents / 1.5))))


def _label_terms(weights: np.ndarray, names: np.ndarray, limit: int = 6) -> list[str]:
    terms: list[str] = []
    for index in np.argsort(weights)[::-1]:
        term = str(names[index])
        # Skip a word already shown inside a two-word term, and vice versa.
        if any(term in kept.split() or kept in term.split() for kept in terms):
            continue
        terms.append(term)
        if len(terms) == limit:
            break
    return terms


def fit_topics(
    matrix: spmatrix, names: np.ndarray, fit_rows: list[int] | None = None
) -> tuple[list[dict], list[tuple[int, float]]]:
    """Return topics (id, terms) and each document's (topic id, share of its topic mass).

    `fit_rows` trains on one copy of each duplicated paper so duplicates do not form
    their own topic; every document is then assigned with the trained model.
    """
    documents = matrix.shape[0]
    training = matrix[fit_rows] if fit_rows is not None else matrix
    if training.shape[0] < 4:
        return [], [(-1, 0.0)] * documents
    model = NMF(
        n_components=min(topic_count(training.shape[0]), training.shape[0] - 1),
        init="nndsvda",
        random_state=0,
        max_iter=500,
    )
    model.fit(training)
    weights = model.transform(matrix)
    topics = [
        {"id": index, "terms": _label_terms(component, names)}
        for index, component in enumerate(model.components_)
    ]
    assignments = []
    for row in weights:
        total = row.sum()
        if total <= 0:
            assignments.append((-1, 0.0))
        else:
            best = int(row.argmax())
            assignments.append((best, float(row[best] / total)))
    return topics, assignments
