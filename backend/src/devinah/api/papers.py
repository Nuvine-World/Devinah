import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from devinah.api.deps import current_user, document_or_404, get_index
from devinah.ingestion.pdf import extract_tables
from devinah.retrieval.index import LibraryIndex, filename_record, paper_id
from devinah.retrieval.related import shared_terms, similar
from devinah.retrieval.search import SORTS, search_library

router = APIRouter(prefix="/api", tags=["papers"], dependencies=[Depends(current_user)])
MAX_UPLOAD = 64 * 1024 * 1024
_METADATA_KEYS = ("title", "author", "subject", "keywords", "creator", "producer", "creationDate")


@router.get("/library/status")
def library_status(index: LibraryIndex = Depends(get_index)) -> dict:
    return index.status()


@router.get("/papers")
def list_papers(
    q: str = Query(default="", max_length=200),
    sort: str = Query(default="relevance"),
    topic: int | None = Query(default=None, ge=0, le=100),
    index: LibraryIndex = Depends(get_index),
) -> dict:
    if sort not in SORTS:
        raise HTTPException(422, f"Sort must be one of: {', '.join(SORTS)}.")
    return search_library(index, q, sort, topic)


def _brief(index: LibraryIndex, key: str) -> dict:
    document = index.documents.get(key) or filename_record(index.files()[key])
    return {
        "id": key,
        "title": document["title"],
        "first_author": document["first_author"],
        "year": document["year"],
    }


@router.get("/papers/{key}")
def paper_detail(key: str, index: LibraryIndex = Depends(get_index)) -> dict:
    document = document_or_404(index, key)
    corpus = index.corpus
    return {
        "id": key,
        "filename": document["filename"],
        "title": document["title"],
        "title_source": document["title_source"],
        "first_author": document["first_author"],
        "byline": document["byline"],
        "year": document["year"],
        "pages": document["page_count"],
        "words": document["word_count"],
        "metadata": {
            k: document["metadata"][k] for k in _METADATA_KEYS if document["metadata"].get(k)
        },
        "abstract": document["abstract"],
        "author_keywords": document["author_keywords"],
        "keyphrases": document["keyphrases"],
        "sections": document["sections"],
        "captions": document["captions"],
        "references": document["references"],
        "topic": corpus.topic_of(key) if corpus else None,
        "duplicates": [
            _brief(index, twin)
            for twin in (corpus.duplicates.get(key, []) if corpus else [])
            if twin in index.files()
        ],
    }


@router.get("/papers/{key}/pdf")
def paper_pdf(key: str, index: LibraryIndex = Depends(get_index)):
    path = index.files().get(key)
    if path is None:
        raise HTTPException(404, "Paper not found.")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")


@router.get("/papers/{key}/tables")
async def paper_tables(key: str, index: LibraryIndex = Depends(get_index)) -> dict:
    document = document_or_404(index, key)
    path = index.files()[key]
    captions = [c for c in document["captions"] if c["kind"] == "table"]
    pages = sorted({c["page"] for c in captions}) or list(
        range(1, min(document["page_count"], 12) + 1)
    )

    def build():
        tables = extract_tables(path, pages)
        for table in tables:
            on_page = [c for c in captions if c["page"] == table["page"]]
            table["caption"] = on_page[0]["text"] if on_page else None
        return tables

    tables = await run_in_threadpool(index.cached, key, "tables", build)
    return {"tables": tables, "captions": captions}


@router.get("/papers/{key}/related")
def related(key: str, index: LibraryIndex = Depends(get_index)) -> dict:
    document_or_404(index, key)
    corpus = index.corpus
    if corpus is None or key not in corpus.position:
        return {"similar": [], "cites": [], "cited_by": [], "pending": True}
    position = corpus.position[key]
    rows = []
    for other, score in similar(position, corpus.vectors):
        other_id = corpus.ids[other]
        rows.append(
            {
                **_brief(index, other_id),
                "score": round(score, 3),
                "shared": shared_terms(corpus.tfidf[position], corpus.tfidf[other], corpus.terms),
            }
        )
    return {
        "similar": rows,
        "cites": [_brief(index, k) for k in corpus.cites.get(key, []) if k in corpus.position],
        "cited_by": [
            _brief(index, k) for k in corpus.cited_by.get(key, []) if k in corpus.position
        ],
        "pending": False,
    }


@router.post("/papers", status_code=201)
async def upload_pdf(
    request: Request,
    filename: str = Query(max_length=220),
    index: LibraryIndex = Depends(get_index),
) -> dict:
    if request.headers.get("content-type") != "application/pdf":
        raise HTTPException(415, "Send an application/pdf body.")
    if (
        Path(filename).name != filename
        or "\\" in filename
        or "\x00" in filename
        or filename.startswith(".")
        or Path(filename).suffix.lower() != ".pdf"
    ):
        raise HTTPException(400, "Choose a PDF with a valid filename.")
    library = index.library_dir
    library.mkdir(parents=True, exist_ok=True)
    target = library / filename
    with NamedTemporaryFile(dir=library, prefix=".upload-") as temporary:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD:
                raise HTTPException(413, "PDFs must be 64 MiB or smaller.")
            temporary.write(chunk)
        temporary.flush()
        temporary.seek(0)
        if temporary.read(5) != b"%PDF-":
            raise HTTPException(400, "The upload does not have a PDF header.")
        try:
            # A hard link publishes the complete file atomically and never overwrites.
            os.link(temporary.name, target)
        except FileExistsError as error:
            raise HTTPException(409, "A file with that name is already in the library.") from error
    index.start()
    return {**filename_record(target), "id": paper_id(target)}
