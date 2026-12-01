from conftest import add_user
from fastapi.testclient import TestClient
from pydantic import SecretStr

from devinah.core.security import hash_password, verify_password
from devinah.main import create_app


def test_password_hash_round_trip():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)
    assert not verify_password("x", "not-a-hash")


def test_login_logout_cycle(settings):
    with TestClient(create_app(settings)) as client:
        add_user(client, "ada")
        assert client.get("/api/auth/session").json()["user"] is None
        assert client.get("/api/papers").status_code == 401

        signed_in = client.post(
            "/api/auth/login", json={"username": "ada", "password": "analytical"}
        )
        assert signed_in.status_code == 200
        assert "httponly" in signed_in.headers["set-cookie"].lower()
        assert "samesite=strict" in signed_in.headers["set-cookie"].lower()
        assert client.get("/api/auth/session").json()["user"] == {"username": "ada"}
        assert client.get("/api/papers").status_code == 200

        assert client.post("/api/auth/logout").status_code == 204
        client.cookies.clear()
        assert client.get("/api/papers").status_code == 401

        wrong = client.post("/api/auth/login", json={"username": "ada", "password": "nope-nope"})
        assert wrong.status_code == 401
        right = client.post("/api/auth/login", json={"username": "ADA", "password": "analytical"})
        assert right.status_code == 200
        assert client.get("/api/auth/me").json() == {"username": "ada"}


def test_logout_revokes_the_session_token(settings):
    with TestClient(create_app(settings)) as client:
        add_user(client, "ada")
        client.post("/api/auth/login", json={"username": "ada", "password": "analytical"})
        token = client.cookies.get("devinah_session")
        client.post("/api/auth/logout")
        client.cookies.set("devinah_session", token)
        assert client.get("/api/auth/me").status_code == 401


def test_signup_records_waitlist_entry_without_creating_account(settings):
    with TestClient(create_app(settings)) as client:
        for email in (" reader@example.com ", "Reader@example.com"):
            joined = client.post("/api/auth/register", json={"email": email})
            assert joined.status_code == 201
            assert joined.json() == {"status": "waitlisted"}
            assert "set-cookie" not in joined.headers
        assert client.post("/api/auth/register", json={"email": "invalid"}).status_code == 422
        assert client.get("/api/auth/session").json()["user"] is None

    with TestClient(create_app(settings)) as restarted:
        with restarted.app.state.store.transaction() as conn:
            entries = conn.execute("SELECT email, created_at FROM waitlist").fetchall()
            assert [(entry["email"], bool(entry["created_at"])) for entry in entries] == [
                ("reader@example.com", True)
            ]
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_repeated_failures_lock_the_account_briefly(settings):
    with TestClient(create_app(settings)) as client:
        add_user(client, "ada")
        for _ in range(5):
            client.post("/api/auth/login", json={"username": "ada", "password": "wrong-pass"})
        locked = client.post("/api/auth/login", json={"username": "ada", "password": "analytical"})
        assert locked.status_code == 429


def test_waitlist_can_be_closed_on_a_fresh_install(settings):
    closed = settings.model_copy(update={"allow_registration": False})
    with TestClient(create_app(closed)) as client:
        assert client.get("/api/auth/session").json()["allow_waitlist"] is False
        assert (
            client.post("/api/auth/register", json={"email": "guest@example.com"}).status_code
            == 403
        )


def test_owner_bootstrap_preserves_existing_account(settings):
    credentials = {"username": settings.library_owner, "password": "original password"}
    settings = settings.model_copy(
        update={"owner_password_hash": SecretStr(hash_password("original password"))}
    )
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        login = client.post("/api/auth/login", json=credentials)
        assert login.status_code == 200
        assert "secure" in login.headers["set-cookie"].lower()

    changed = settings.model_copy(
        update={"owner_password_hash": SecretStr(hash_password("changed password"))}
    )
    with TestClient(create_app(changed)) as client:
        assert client.post("/api/auth/login", json=credentials).status_code == 200
