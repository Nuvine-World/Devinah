"""The library index: parsed documents (cached on disk) plus corpus-level models.

Parsing happens once per file version and is cached as JSON under the state directory.
Corpus models (BM25, TF-IDF, LSA, NMF topics, citation links) are rebuilt in memory
whenever the set of PDFs changes; with ~200 papers that takes a few seconds.
"""

import hashlib
import json
import logging
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from devinah.ingestion.names import first_author, parse_filename
from devinah.ingestion.pdf import PARSER_VERSION, parse_pdf
from devinah.nlp.text import STOP_WORDS, stems
from devinah.nlp.topics import fit_topics
from devinah.retrieval.related import link_citations

logger = logging.getLogger(__name__)


def paper_id(path: Path) -> str:
    return hashlib.sha256(path.name.encode()).hexdigest()


def filename_record(path: Path) -> dict:
    """What we know before parsing: identity from the Author_Year_Title filename."""
    author_part, year, title, underscored = parse_filename(path.stem)
    author = first_author(author_part, "", underscored)
    return {
        "filename": path.name,
        "title": title,
        "first_author": author[0] if author else None,
        "author_sort": author[1] if author else None,
        "year": year,
        "keyphrases": [],
        "author_keywords": [],
    }


def _parse_job(path: str) -> tuple[str, dict | None, str | None]:
    try:
        return path, parse_pdf(Path(path)), None
    except Exception as error:  # noqa: BLE001 - one bad PDF must not stop the library
        return path, None, f"{type(error).__name__}: {error}"


def _paper_text(document: dict, words: int = 9000) -> str:
    body = " ".join(chunk["text"] for chunk in document["chunks"])
    parts = [
        document["title"],
        document["title"],
        " ".join(document["keyphrases"] + document["author_keywords"]),
        (document.get("abstract") or {}).get("text", ""),
        " ".join(body.split()[:words]),
    ]
    return " ".join(parts)


class Corpus:
    """Models over every parsed paper. Immutable once built; replaced on change."""

    def __init__(self, documents: dict[str, dict]):
        self.ids = sorted(documents)
        self.position = {paper: i for i, paper in enumerate(self.ids)}
        self.documents = documents

        # Chunk-level BM25 for passages; each paper owns a contiguous range of rows.
        self.chunk_rows: list[tuple[str, int]] = []
        self.chunk_range: dict[str, tuple[int, int]] = {}
        chunk_tokens: list[list[str]] = []
        for paper in self.ids:
            start = len(self.chunk_rows)
            for number, chunk in enumerate(documents[paper]["chunks"]):
                self.chunk_rows.append((paper, number))
                chunk_tokens.append(stems(f"{chunk['section']} {chunk['text']}"))
            self.chunk_range[paper] = (start, len(self.chunk_rows))
        self.chunk_bm25 = BM25Okapi(chunk_tokens) if any(chunk_tokens) else None

        # Two paper-level BM25 fields: what the paper is *about* (title, keywords,
        # abstract) and what it merely mentions (body). Long surveys mention everything,
        # so the "about" field gets most of the weight when ranking.
        about_tokens, body_tokens = [], []
        self.about_stems: dict[str, set[str]] = {}
        for paper in self.ids:
            document = documents[paper]
            phrases = " ".join(document["keyphrases"] + document["author_keywords"])
            abstract = (document.get("abstract") or {}).get("text", "")
            about = stems(document["title"]) * 2 + stems(phrases) + stems(abstract)
            about_tokens.append(about)
            self.about_stems[paper] = set(about)
            body = " ".join(chunk["text"] for chunk in document["chunks"][:120])
            body_tokens.append(stems(body))
        self.about_bm25 = BM25Okapi(about_tokens) if any(about_tokens) else None
        self.body_bm25 = BM25Okapi(body_tokens) if any(body_tokens) else None

        # TF-IDF -> LSA vectors (similarity) and NMF topics.
        count = len(self.ids)
        self.vectorizer = TfidfVectorizer(
            stop_words=sorted(STOP_WORDS),
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9\-]+\b",
            ngram_range=(1, 2),
            max_df=0.5 if count >= 10 else 1.0,
            min_df=2 if count >= 10 else 1,
            max_features=30000,
            sublinear_tf=True,
        )
        texts = [_paper_text(documents[paper]) for paper in self.ids]
        self.tfidf = self.vectorizer.fit_transform(texts) if count else None
        self.terms = self.vectorizer.get_feature_names_out() if count else np.array([])
        if count >= 3 and self.tfidf is not None and self.tfidf.shape[1] > 2:
            components = min(100, count - 1, self.tfidf.shape[1] - 1)
            lsa = TruncatedSVD(n_components=components, random_state=0).fit_transform(self.tfidf)
            self.vectors = normalize(lsa)
        elif self.tfidf is not None:
            self.vectors = normalize(self.tfidf.toarray())
        else:
            self.vectors = np.zeros((0, 0))
        # Near-identical TF-IDF vectors mean the same paper was added twice.
        self.duplicates: dict[str, list[str]] = {}
        representatives = list(range(count))
        if self.tfidf is not None and count > 1:
            similarity = (self.tfidf @ self.tfidf.T).toarray()
            np.fill_diagonal(similarity, 0)
            representatives = []
            for i, paper in enumerate(self.ids):
                twins = [self.ids[j] for j in np.nonzero(similarity[i] > 0.9)[0]]
                if twins:
                    self.duplicates[paper] = twins
                if not any(self.position[twin] < i for twin in twins):
                    representatives.append(i)
        if self.tfidf is not None:
            self.topics, self.assignments = fit_topics(self.tfidf, self.terms, representatives)
        else:
            self.topics, self.assignments = [], []
        self.cites = link_citations(self.ids, documents)
        self.cited_by: dict[str, list[str]] = {}
        for citing, cited in self.cites.items():
            for target in cited:
                self.cited_by.setdefault(target, []).append(citing)

    def topic_of(self, paper: str) -> dict | None:
        if paper not in self.position or not self.assignments:
            return None
        topic, weight = self.assignments[self.position[paper]]
        if topic < 0:
            return None
        return {"id": topic, "terms": self.topics[topic]["terms"][:3], "weight": round(weight, 3)}


class LibraryIndex:
    def __init__(self, library_dir: Path, state_dir: Path, workers: int = 4):
        self.library_dir = library_dir
        self.cache_dir = state_dir / "cache" / "parsed"
        self.workers = workers
        self.documents: dict[str, dict] = {}
        self.corpus: Corpus | None = None
        self.state = "idle"
        self.done = 0
        self.total = 0
        self.failures: dict[str, str] = {}
        self._refresh_lock = threading.Lock()
        self._parse_lock = threading.Lock()
        self._again = threading.Event()
        self._thread: threading.Thread | None = None
        self.derived: dict[tuple[str, str], object] = {}

    # Files -----------------------------------------------------------------
    def files(self) -> dict[str, Path]:
        if not self.library_dir.is_dir():
            return {}
        return {
            paper_id(path): path
            for path in sorted(self.library_dir.iterdir())
            if path.suffix.lower() == ".pdf" and path.is_file() and not path.is_symlink()
        }

    def _cache_path(self, path: Path) -> Path:
        stat = path.stat()
        key = f"{path.name}|{stat.st_size}|{stat.st_mtime_ns}|{PARSER_VERSION}"
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def _load_cached(self, path: Path) -> dict | None:
        try:
            return json.loads(self._cache_path(path).read_text())
        except (OSError, ValueError):
            return None

    def _store(self, path: Path, document: dict) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        target = self._cache_path(path)
        with NamedTemporaryFile("w", dir=self.cache_dir, delete=False, suffix=".tmp") as handle:
            json.dump(document, handle)
        os.replace(handle.name, target)

    # Status ----------------------------------------------------------------
    def status(self) -> dict:
        return {
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "failed": len(self.failures),
        }

    @property
    def ready(self) -> bool:
        return self.corpus is not None

    # Building --------------------------------------------------------------
    def start(self) -> None:
        """Refresh in a background thread; repeated calls coalesce."""
        self._again.set()
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="library-index", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while self._again.is_set():
            self._again.clear()
            try:
                self.refresh(parallel=self.workers > 1)
            except Exception:  # noqa: BLE001 - keep serving the previous corpus
                logger.exception("Library indexing failed")
                self.state = "error"

    def refresh(self, parallel: bool = False) -> None:
        with self._refresh_lock:
            files = self.files()
            self.state = "indexing"
            self.total = len(files)
            documents: dict[str, dict] = {}
            pending: list[tuple[str, Path]] = []
            for key, path in files.items():
                cached = self.documents.get(key)
                if cached and cached.get("_cache") == self._cache_path(path).name:
                    documents[key] = cached
                elif (loaded := self._load_cached(path)) is not None:
                    loaded["_cache"] = self._cache_path(path).name
                    documents[key] = loaded
                else:
                    pending.append((key, path))
            self.done = len(documents)
            by_path = {str(path): key for key, path in pending}
            if pending:
                if parallel and len(pending) > 1:
                    with ProcessPoolExecutor(max_workers=self.workers) as pool:
                        results = pool.map(_parse_job, list(by_path), chunksize=2)
                        self._collect(results, by_path, files, documents)
                else:
                    self._collect(map(_parse_job, by_path), by_path, files, documents)
            self.documents = documents
            self.corpus = Corpus(documents)
            self.derived = {
                key: value for key, value in self.derived.items() if key[0] in documents
            }
            self.state = "ready"

    def _collect(self, results, by_path, files, documents) -> None:
        for path, document, error in results:
            key = by_path[path]
            if document is None:
                self.failures[files[key].name] = error or "unknown error"
                logger.warning("Could not parse %s: %s", files[key].name, error)
            else:
                self._store(files[key], document)
                document["_cache"] = self._cache_path(files[key]).name
                documents[key] = document
                # Make the paper usable before the whole library finishes.
                self.documents[key] = document
            self.done += 1

    # Access ----------------------------------------------------------------
    def document(self, key: str) -> dict:
        """Parsed document, parsing this one file now if the background job has not."""
        if key in self.documents:
            return self.documents[key]
        path = self.files().get(key)
        if path is None:
            raise KeyError(key)
        with self._parse_lock:
            if key in self.documents:
                return self.documents[key]
            document = self._load_cached(path)
            if document is None:
                document = parse_pdf(path)
                self._store(path, document)
            document["_cache"] = self._cache_path(path).name
            self.documents[key] = document
            return document

    def cached(self, key: str, kind: str, build):
        """Memoize per-paper derived results (summary, glossary, audit)."""
        token = (key, kind)
        if token not in self.derived:
            self.derived[token] = build()
        return self.derived[token]

    def passages(self, key: str, query_stems: list[str], limit: int = 6) -> list[dict]:
        """Best chunks within one paper for the given stems (BM25)."""
        document = self.document(key)
        corpus = self.corpus
        if corpus and corpus.chunk_bm25 and key in corpus.chunk_range:
            start, end = corpus.chunk_range[key]
            if start == end or not query_stems:
                return []
            scores = corpus.chunk_bm25.get_batch_scores(query_stems, list(range(start, end)))
        else:
            # Paper parsed after the last corpus build: score it on its own.
            tokens = [stems(f"{c['section']} {c['text']}") for c in document["chunks"]]
            if not tokens or not query_stems:
                return []
            scores = BM25Okapi(tokens).get_scores(query_stems)
        order = np.argsort(scores)[::-1][:limit]
        return [
            {**document["chunks"][int(i)], "chunk": int(i), "score": float(scores[i])}
            for i in order
            if scores[i] > 0
        ]
