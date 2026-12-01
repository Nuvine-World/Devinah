import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from devinah.api.deps import (
    User,
    current_user,
    document_or_404,
    get_index,
    model_choice,
    model_client,
)
from devinah.generation.providers import ModelChoice
from devinah.retrieval.index import LibraryIndex
from devinah.workflows import reproducibility, study

router = APIRouter(prefix="/api", tags=["study"], dependencies=[Depends(current_user)])


class AskBody(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    use_model: bool = True


class ExplainBody(BaseModel):
    concept: str = Field(min_length=1, max_length=120)
    use_model: bool = True


class FlashcardBody(BaseModel):
    count: int = Field(default=10, ge=3, le=30)
    use_model: bool = True


class CompareBody(BaseModel):
    paper_ids: list[str] = Field(min_length=2, max_length=4)
    use_model: bool = True


class ChecklistItem(BaseModel):
    id: str = Field(max_length=40)
    category: str = Field(max_length=80)
    label: str = Field(max_length=200)
    value: str = Field(default="", max_length=1000)
    source: str = Field(pattern=r"^(reported|suggested|user)$")
    status: str = Field(pattern=r"^(verified|ambiguous|contradictory|not_found|user)$")
    page: int | None = Field(default=None, ge=1)
    done: bool = False
    note: str = Field(default="", max_length=1000)


class ChecklistBody(BaseModel):
    items: list[ChecklistItem] = Field(max_length=200)


def _choice(use_model: bool, choice: ModelChoice) -> ModelChoice | None:
    return choice if use_model and choice.enabled else None


@router.get("/papers/{key}/summary")
async def summary(key: str, index: LibraryIndex = Depends(get_index)) -> dict:
    document = document_or_404(index, key)
    sentences = await run_in_threadpool(study.summary_sentences, index, key)
    return {"abstract": document["abstract"], "key_sentences": sentences}


@router.get("/papers/{key}/glossary")
async def glossary(key: str, index: LibraryIndex = Depends(get_index)) -> dict:
    document_or_404(index, key)
    return {"terms": await run_in_threadpool(study.glossary, index, key)}


@router.post("/papers/{key}/ask")
async def ask(
    key: str,
    body: AskBody,
    request: Request,
    index: LibraryIndex = Depends(get_index),
    choice: ModelChoice = Depends(model_choice),
) -> dict:
    document_or_404(index, key)
    selected = _choice(body.use_model, choice)
    async with model_client(request, choice) as client:
        return await study.ask(index, key, body.question.strip(), selected, client)


@router.post("/papers/{key}/explain")
async def explain(
    key: str,
    body: ExplainBody,
    request: Request,
    index: LibraryIndex = Depends(get_index),
    choice: ModelChoice = Depends(model_choice),
) -> dict:
    document_or_404(index, key)
    await run_in_threadpool(study.glossary, index, key)
    async with model_client(request, choice) as client:
        return await study.explain(
            index, key, body.concept.strip(), _choice(body.use_model, choice), client
        )


@router.post("/papers/{key}/flashcards")
async def flashcards(
    key: str,
    body: FlashcardBody,
    request: Request,
    index: LibraryIndex = Depends(get_index),
    choice: ModelChoice = Depends(model_choice),
) -> dict:
    document_or_404(index, key)
    await run_in_threadpool(study.audit, index, key)
    await run_in_threadpool(study.glossary, index, key)
    async with model_client(request, choice) as client:
        return await study.flashcards(
            index, key, body.count, _choice(body.use_model, choice), client
        )


@router.get("/papers/{key}/reproducibility")
async def reproducibility_audit(
    key: str,
    request: Request,
    review: bool = False,
    index: LibraryIndex = Depends(get_index),
    choice: ModelChoice = Depends(model_choice),
) -> dict:
    document_or_404(index, key)
    result = await run_in_threadpool(study.audit, index, key)
    if review:
        if not choice.enabled:
            raise HTTPException(409, "Choose a language model in Settings to review the audit.")
        async with model_client(request, choice) as client:
            return await study.review_audit(index, key, choice, client)
    return {**result, "notes": []}


@router.get("/papers/{key}/checklist")
async def get_checklist(
    key: str,
    request: Request,
    user: User = Depends(current_user),
    index: LibraryIndex = Depends(get_index),
) -> dict:
    document_or_404(index, key)
    with request.app.state.store.transaction() as conn:
        row = conn.execute(
            "SELECT items, updated_at FROM checklists WHERE user_id = ? AND paper_id = ?",
            (user.id, key),
        ).fetchone()
    if row:
        return {"items": json.loads(row["items"]), "saved_at": row["updated_at"]}
    result = await run_in_threadpool(study.audit, index, key)
    return {"items": reproducibility.checklist(result), "saved_at": None}


@router.put("/papers/{key}/checklist")
def save_checklist(
    key: str,
    body: ChecklistBody,
    request: Request,
    user: User = Depends(current_user),
    index: LibraryIndex = Depends(get_index),
) -> dict:
    document_or_404(index, key)
    items = json.dumps([item.model_dump() for item in body.items])
    with request.app.state.store.transaction() as conn:
        conn.execute(
            "INSERT INTO checklists (user_id, paper_id, items) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, paper_id) DO UPDATE SET items = excluded.items, "
            "updated_at = datetime('now')",
            (user.id, key, items),
        )
        saved = conn.execute(
            "SELECT updated_at FROM checklists WHERE user_id = ? AND paper_id = ?", (user.id, key)
        ).fetchone()
    return {"saved_at": saved["updated_at"]}


@router.delete("/papers/{key}/checklist", status_code=204)
def reset_checklist(
    key: str,
    request: Request,
    user: User = Depends(current_user),
    index: LibraryIndex = Depends(get_index),
) -> None:
    document_or_404(index, key)
    with request.app.state.store.transaction() as conn:
        conn.execute("DELETE FROM checklists WHERE user_id = ? AND paper_id = ?", (user.id, key))


@router.post("/compare")
async def compare(
    body: CompareBody,
    request: Request,
    index: LibraryIndex = Depends(get_index),
    choice: ModelChoice = Depends(model_choice),
) -> dict:
    keys = list(dict.fromkeys(body.paper_ids))
    if len(keys) < 2:
        raise HTTPException(422, "Choose at least two different papers.")
    for key in keys:
        document_or_404(index, key)
        await run_in_threadpool(study.audit, index, key)
    async with model_client(request, choice) as client:
        return await study.compare(index, keys, _choice(body.use_model, choice), client)


@router.get("/topics")
def topics(index: LibraryIndex = Depends(get_index)) -> dict:
    corpus = index.corpus
    if corpus is None:
        return {"topics": [], "unassigned": 0, "index": index.status()}
    groups: dict[int, list[dict]] = {topic["id"]: [] for topic in corpus.topics}
    unassigned = 0
    for paper, (topic, weight) in zip(corpus.ids, corpus.assignments, strict=True):
        if topic < 0:
            unassigned += 1
            continue
        document = corpus.documents[paper]
        groups[topic].append(
            {
                "id": paper,
                "title": document["title"],
                "first_author": document["first_author"],
                "year": document["year"],
                "weight": round(weight, 3),
            }
        )
    result = []
    for topic in corpus.topics:
        papers = sorted(groups[topic["id"]], key=lambda p: -p["weight"])
        result.append({"id": topic["id"], "terms": topic["terms"], "papers": papers})
    result.sort(key=lambda topic: -len(topic["papers"]))
    return {"topics": result, "unassigned": unassigned, "index": index.status()}
