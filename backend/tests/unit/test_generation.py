import asyncio
import json

import httpx
import pytest

from devinah.generation.grounding import (
    check_sentences,
    is_insufficient,
    parse_aspects,
    parse_flashcards,
    split_general,
)
from devinah.generation.providers import ModelChoice, ProviderError, complete, list_models

PASSAGES = [
    {
        "page": 4,
        "section": "3 Experiments",
        "text": "We train with the Adam optimizer and a learning rate of 0.0002.",
    },
    {"page": 5, "section": "3 Experiments", "text": "We evaluate on the KITTI validation split."},
]


def test_citations_are_validated_and_support_is_measured():
    text = (
        "The authors use Adam with a learning rate of 0.0002 [1]. "
        "They evaluate on KITTI. [2] "
        "The model also uses quantum annealing [2]. "
        "It is the best method ever. "
        "See also [7]."
    )
    sentences, notes = check_sentences(text, PASSAGES)
    assert sentences[0] == {
        "text": "The authors use Adam with a learning rate of 0.0002.",
        "citations": [1],
        "support": "supported",
    }
    assert sentences[1]["citations"] == [2] and sentences[1]["support"] == "supported"
    assert sentences[2]["support"] == "weak"
    assert sentences[3]["support"] == "uncited"
    assert any("do not exist: [7]" in note for note in notes)


def test_insufficient_marker_and_general_background_split():
    assert is_insufficient("INSUFFICIENT_EVIDENCE")
    assert not is_insufficient("The paper uses Adam [1].")
    grounded, background = split_general("A pillar is a column [1].\nGENERAL: Pillars are columns.")
    assert grounded == "A pillar is a column [1]." and background == "Pillars are columns."


def test_flashcards_without_a_valid_source_are_dropped():
    text = "Q: Which optimizer?\nA: Adam\nSOURCE: [1]\n\nQ: Invented?\nA: Yes\nSOURCE: [9]"
    cards = parse_flashcards(text, PASSAGES)
    assert len(cards) == 1 and cards[0]["page"] == 4 and cards[0]["back"] == "Adam"


def test_compare_aspects_parse_and_not_stated():
    text = (
        "PROBLEM: NOT STATED\nMETHOD: Adam training [1]\n"
        "DATA: KITTI validation [2]\nRESULTS: NOT STATED"
    )
    aspects = parse_aspects(text, PASSAGES)
    assert aspects["problem"]["text"] is None
    assert aspects["method"]["citations"] == [1]
    assert aspects["limitations"]["text"] is None


def _run(coroutine):
    return asyncio.run(coroutine)


def test_each_provider_request_shape_and_reply():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        seen[request.url.host] = (request.headers, body)
        if request.url.host == "api.anthropic.com":
            return httpx.Response(200, json={"content": [{"type": "text", "text": "Adam [1]."}]})
        if request.url.host == "api.openai.com":
            return httpx.Response(200, json={"choices": [{"message": {"content": "Adam [1]."}}]})
        return httpx.Response(200, json={"message": {"content": "<think>hmm</think>Adam [1]."}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            replies = []
            for choice in (
                ModelChoice("anthropic", "claude-opus-5-5", "sk-ant-test"),
                ModelChoice("openai", "gpt-test", "sk-test"),
                ModelChoice("ollama", "qwen3:4b"),
            ):
                replies.append(await complete(choice, "system", "prompt", client))
            return replies

    assert _run(go()) == ["Adam [1].", "Adam [1].", "Adam [1]."]
    headers, body = seen["api.anthropic.com"]
    assert headers["x-api-key"] == "sk-ant-test" and body["system"] == "system"
    assert body["messages"] == [{"role": "user", "content": "prompt"}]
    headers, body = seen["api.openai.com"]
    assert headers["authorization"] == "Bearer sk-test" and body["messages"][0]["role"] == "system"
    _, body = seen["127.0.0.1"]
    assert body["stream"] is False and body["model"] == "qwen3:4b"


def test_provider_errors_are_friendly_and_secret_free():
    def handler(request):
        return httpx.Response(400, json={"error": {"message": request.headers["x-api-key"]}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await complete(ModelChoice("anthropic", "m", "sk-ant-secret"), "s", "p", client)

    with pytest.raises(ProviderError) as error:
        _run(go())
    assert "HTTP 400" in str(error.value)
    assert "sk-ant-secret" not in str(error.value)


def test_model_lists_filter_non_chat_models():
    def handler(request):
        if request.url.host == "api.openai.com":
            ids = ["gpt-test", "text-embedding-3-small", "gpt-test-audio", "o9-mini", "whisper-1"]
            return httpx.Response(200, json={"data": [{"id": i} for i in ids]})
        return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}, {"name": "llama3.2:3b"}]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return (
                await list_models(ModelChoice("openai", None, "sk-test"), client),
                await list_models(ModelChoice("ollama"), client),
            )

    openai, ollama = _run(go())
    assert openai == ["o9-mini", "gpt-test"]
    assert ollama == ["llama3.2:3b", "qwen3:4b"]
