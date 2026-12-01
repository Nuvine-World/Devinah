import json

import httpx
import pymupdf
from conftest import POINT_PAPER, add_user, write_paper
from fastapi.testclient import TestClient


def _ids(client):
    papers = client.get("/api/papers", params={"sort": "author"}).json()["papers"]
    return {paper["first_author"]: paper["id"] for paper in papers}


def _indexed(client):
    client.app.state.index.refresh()
    return _ids(client)


def test_upload_validates_and_stores_pdfs(client, settings):
    url = "/api/papers?filename=Chen_Li_2024_Sensor_Fusion.pdf"
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Sensor fusion notes", fontsize=12)
    payload = document.tobytes()
    headers = {"Content-Type": "application/pdf"}
    created = client.post(url, content=payload, headers=headers)
    assert created.status_code == 201
    assert created.json()["first_author"] == "Chen, Li" and created.json()["year"] == 2024
    assert client.post(url, content=payload, headers=headers).status_code == 409
    assert (
        client.post(url.replace("Chen", "Other"), content=b"not a pdf", headers=headers).status_code
        == 400
    )
    assert (
        client.post("/api/papers?filename=../x.pdf", content=payload, headers=headers).status_code
        == 400
    )
    assert client.get(f"/api/papers/{created.json()['id']}/pdf").content == payload


def test_search_parses_queries_and_sorts(client, library):
    ids = _indexed(client)
    assert set(ids) == {"Lang, Alex", "Alahi, Alexandre"}

    result = client.get("/api/papers", params={"q": "lidar pillar detection"}).json()
    assert result["query"]["terms"] == ["lidar", "pillar", "detection"]
    top = result["papers"][0]
    assert top["first_author"] == "Lang, Alex"
    assert set(top["matched"]) >= {"lidar", "pillar"}
    assert top["evidence"]["page"] >= 1

    by_author = client.get("/api/papers", params={"q": "trajectory by Alahi"}).json()
    assert by_author["query"]["author"] == "Alahi"
    assert [p["first_author"] for p in by_author["papers"]] == ["Alahi, Alexandre"]

    older = client.get("/api/papers", params={"q": "before 2018"}).json()["papers"]
    assert [p["year"] for p in older] == [2016]
    names = [
        p["first_author"]
        for p in client.get("/api/papers", params={"sort": "author"}).json()["papers"]
    ]
    assert names == ["Alahi, Alexandre", "Lang, Alex"]
    assert client.get("/api/papers", params={"sort": "bogus"}).status_code == 422


def test_paper_detail_keeps_structure(client, library):
    ids = _indexed(client)
    detail = client.get(f"/api/papers/{ids['Lang, Alex']}").json()
    assert detail["title"] == POINT_PAPER["title"]
    assert [s["title"] for s in detail["sections"]][1:4] == [
        "1 Introduction",
        "2 Method",
        "3 Experiments",
    ]
    assert len(detail["references"]) == 2
    assert client.get("/api/papers/unknown").status_code == 404


def test_private_libraries_isolate_collection_and_uploads(client, library):
    owner_ids = list(_ids(client).values())
    paper_url = f"/api/papers/{owner_ids[0]}"
    pdf = client.get(f"{paper_url}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["cache-control"] == "private, no-store"
    add_user(client, "guest")

    guest = TestClient(client.app)
    assert (
        guest.post(
            "/api/auth/login", json={"username": "guest", "password": "analytical"}
        ).status_code
        == 200
    )
    assert guest.get("/api/library/status").json()["total"] == 0
    assert guest.get("/api/papers?q=lidar").json()["papers"] == []
    assert guest.get("/api/topics").json()["topics"] == []
    for suffix in ("", "/pdf", "/related", "/summary", "/checklist"):
        assert guest.get(f"{paper_url}{suffix}").status_code == 404
    assert guest.delete(f"{paper_url}/checklist").status_code == 404
    assert (
        guest.post(f"{paper_url}/ask", json={"question": "Which optimizer was used?"}).status_code
        == 404
    )
    assert guest.post("/api/compare", json={"paper_ids": owner_ids}).status_code == 404

    added = guest.post(
        "/api/papers?filename=Guest_2026_Private_Notes.pdf",
        content=pdf.content,
        headers={"Content-Type": "application/pdf"},
    )
    assert added.status_code == 201
    guest_pdf = f"/api/papers/{added.json()['id']}/pdf"
    assert guest.get(guest_pdf).content == pdf.content
    assert client.get(guest_pdf).status_code == 404


def test_ask_without_a_model_quotes_evidence_or_reports_insufficiency(client, library):
    paper = _indexed(client)["Lang, Alex"]
    answer = client.post(
        f"/api/papers/{paper}/ask",
        json={"question": "Which optimizer and learning rate were used?"},
    ).json()
    assert answer["status"] == "answered" and answer["mode"] == "extractive"
    assert answer["intent"]["label"] == "hyperparameters"
    quoted = " ".join(s["text"] for s in answer["sentences"])
    assert "Adam optimizer" in quoted
    cited = answer["passages"][answer["sentences"][0]["citations"][0] - 1]
    assert cited["page"] >= 1 and cited["section"] == "3 Experiments"

    missing = client.post(
        f"/api/papers/{paper}/ask",
        json={"question": "What is the price of the quantum hardware warranty?"},
    ).json()
    assert missing["status"] == "insufficient_evidence"
    assert missing["sentences"] == []


def test_ask_with_a_model_validates_citations(client, library):
    paper = _indexed(client)["Lang, Alex"]
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "text",
                        "text": "They train with Adam at a learning rate of 0.0002 [1]. "
                        "It also uses magic [9].",
                    }
                ]
            },
        )

    client.app.state.model_transport = httpx.MockTransport(handler)
    saved = client.put(
        "/api/settings/model", json={"provider": "anthropic", "anthropic_key": "sk-ant-test-key"}
    )
    assert saved.status_code == 200 and saved.json()["anthropic_key"] == "…-key"
    assert "sk-ant-test-key" not in saved.text

    answer = client.post(
        f"/api/papers/{paper}/ask",
        json={"question": "What optimizer and learning rate did they use?"},
    ).json()
    assert answer["mode"] == "model" and answer["model"].startswith("Claude")
    assert answer["sentences"][0]["support"] == "supported"
    assert answer["sentences"][1]["support"] == "uncited"
    assert any("do not exist" in note for note in answer["notes"])
    assert "[1] (page" in requests[0]["messages"][0]["content"]

    offline = client.post(
        f"/api/papers/{paper}/ask",
        json={"question": "What optimizer was used?", "use_model": False},
    ).json()
    assert offline["mode"] == "extractive"


def test_model_failure_falls_back_to_quotes(client, library):
    paper = _indexed(client)["Lang, Alex"]
    client.app.state.model_transport = httpx.MockTransport(lambda request: httpx.Response(429))
    client.put(
        "/api/settings/model",
        json={"provider": "openai", "openai_key": "sk-test-1234", "openai_model": "gpt-test"},
    )
    answer = client.post(
        f"/api/papers/{paper}/ask", json={"question": "Which optimizer was used?"}
    ).json()
    assert answer["mode"] == "extractive" and answer["sentences"]
    assert any("rate limit" in note for note in answer["notes"])


def test_audit_checklist_and_flashcards(client, library):
    paper = _indexed(client)["Lang, Alex"]
    audit = client.get(f"/api/papers/{paper}/reproducibility").json()
    fields = {f["key"]: f for f in audit["fields"]}
    assert (
        fields["learning_rate"]["value"] == "0.0002"
        and fields["learning_rate"]["status"] == "verified"
    )
    assert fields["batch_size"]["value"] == "2"
    assert fields["epochs"]["value"] == "160 epochs"
    assert fields["hardware"]["status"] == "verified"
    assert fields["weight_decay"]["status"] == "not_found"
    assert client.get(f"/api/papers/{paper}/reproducibility?review=true").status_code == 409

    generated = client.get(f"/api/papers/{paper}/checklist").json()
    assert generated["saved_at"] is None
    items = generated["items"]
    items[0]["done"] = True
    items.append(
        {
            "id": "mine",
            "category": "Notes",
            "label": "Ask authors about seeds",
            "value": "",
            "source": "user",
            "status": "user",
            "page": None,
            "done": False,
            "note": "",
        }
    )
    assert client.put(f"/api/papers/{paper}/checklist", json={"items": items}).status_code == 200
    saved = client.get(f"/api/papers/{paper}/checklist").json()
    assert saved["saved_at"] and saved["items"][0]["done"] and saved["items"][-1]["id"] == "mine"
    assert client.delete(f"/api/papers/{paper}/checklist").status_code == 204
    assert client.get(f"/api/papers/{paper}/checklist").json()["saved_at"] is None

    cards = client.post(f"/api/papers/{paper}/flashcards", json={"count": 6}).json()["cards"]
    assert cards and all(card["page"] >= 1 for card in cards)
    assert any(
        card["kind"] == "abbreviation" and card["back"] == "Bird's Eye View" for card in cards
    )


def test_explain_compare_related_and_topics(client, library):
    ids = _indexed(client)
    explained = client.post(
        f"/api/papers/{ids['Lang, Alex']}/explain", json={"concept": "BEV"}
    ).json()
    assert explained["glossary"][0]["expansion"] == "Bird's Eye View"
    assert explained["passages"]

    compared = client.post(
        "/api/compare", json={"paper_ids": [ids["Lang, Alex"], ids["Alahi, Alexandre"]]}
    ).json()
    assert [p["letter"] for p in compared["papers"]] == ["A", "B"]
    first, second = compared["papers"]
    assert first["settings"]["datasets"]["value"] == "KITTI"
    assert second["settings"]["optimizer"]["value"] == "RMSprop"
    assert first["aspects"]["data"]["page"] >= 1
    assert (
        client.post("/api/compare", json={"paper_ids": [ids["Lang, Alex"]] * 2}).status_code == 422
    )

    related = client.get(f"/api/papers/{ids['Lang, Alex']}/related").json()
    assert related["pending"] is False
    assert client.get("/api/topics").status_code == 200
    assert client.get(f"/api/papers/{ids['Lang, Alex']}/summary").json()["key_sentences"]
    assert any(
        t["term"] == "BEV"
        for t in client.get(f"/api/papers/{ids['Lang, Alex']}/glossary").json()["terms"]
    )


def test_settings_require_keys_and_list_models(client):
    assert client.put("/api/settings/model", json={"provider": "anthropic"}).status_code == 422
    assert (
        client.put(
            "/api/settings/model", json={"provider": "ollama", "ollama_model": "qwen3:4b"}
        ).json()["provider"]
        == "ollama"
    )

    client.app.state.model_transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
    )
    assert client.post("/api/settings/model/models", json={"provider": "ollama"}).json() == {
        "models": ["qwen3:4b"]
    }
    client.app.state.model_transport = httpx.MockTransport(lambda request: httpx.Response(401))
    failed = client.post(
        "/api/settings/model/models", json={"provider": "openai", "api_key": "sk-bad-key"}
    )
    assert failed.status_code == 502 and "rejected" in failed.json()["detail"]


def test_provider_keys_are_account_scoped_and_validation_never_echoes_them(client):
    secret = "sk-test-private-key"
    settings_url = "/api/settings/model"
    body = {"provider": "openai", "openai_model": "gpt-test", "openai_key": secret}
    invalid = client.put(settings_url, json={**body, "provider": "invalid"})
    assert invalid.status_code == 422 and secret not in invalid.text
    saved = client.put(settings_url, json={**body, "anthropic_key": "sk-test-anthropic"})
    assert saved.status_code == 200 and secret not in saved.text
    with client.app.state.store.transaction() as conn:
        encrypted = conn.execute("SELECT openai_key FROM model_settings").fetchone()[0]
    assert secret not in encrypted
    assert client.app.state.secrets.decrypt(encrypted) == secret

    add_user(client, "guest")
    guest = TestClient(client.app)
    guest.post("/api/auth/login", json={"username": "guest", "password": "analytical"})
    assert guest.get(settings_url).json()["openai_key"] is None
    guest.delete(f"{settings_url}/keys/openai")
    assert client.get(settings_url).json()["openai_key"] == "…-key"

    removed_inactive = client.delete(f"{settings_url}/keys/anthropic").json()
    assert removed_inactive["anthropic_key"] is None
    assert removed_inactive["provider"] == "openai"
    removed_active = client.delete(f"{settings_url}/keys/openai").json()
    assert removed_active["openai_key"] is None
    assert removed_active["provider"] == "none"


def test_new_uploads_are_indexed_in_the_background(client, settings):
    write_paper(settings.library_dir, "Lang_Alex_2019_Pillar_Encoders.pdf", POINT_PAPER)
    index = client.app.state.index
    index.start()
    index._thread.join(timeout=60)
    assert index.status()["state"] == "ready" and index.status()["done"] == 1
