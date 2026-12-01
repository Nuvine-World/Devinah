import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from devinah.api.deps import SESSION_COOKIE, User, current_user
from devinah.core.security import new_session_token, token_digest, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
_FAILURE_LIMIT = 5
_LOCKOUT_SECONDS = 60


class WaitlistBody(BaseModel):
    email: str = Field(
        max_length=254,
        pattern=r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$",
    )

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=256)


def _start_session(request: Request, response: Response, user_id: int) -> None:
    settings = request.app.state.settings
    token = new_session_token()
    expires = datetime.now(UTC) + timedelta(days=settings.session_days)
    with request.app.state.store.transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= datetime('now')")
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_digest(token), user_id, expires.strftime("%Y-%m-%d %H:%M:%S")),
        )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )


@router.get("/session")
def session(request: Request) -> dict:
    """Who is signed in (if anyone) and whether the waitlist is open."""
    try:
        user: User | None = current_user(request)
    except HTTPException:
        user = None
    return {
        "user": {"username": user.username} if user else None,
        "allow_waitlist": request.app.state.settings.allow_registration,
    }


@router.post("/register", status_code=201)
def register(body: WaitlistBody, request: Request) -> dict:
    if not request.app.state.settings.allow_registration:
        raise HTTPException(403, "The waitlist is closed.")
    with request.app.state.store.transaction() as conn:
        conn.execute(
            "INSERT INTO waitlist (email) VALUES (?) ON CONFLICT (email) DO NOTHING",
            (body.email,),
        )
    return {"status": "waitlisted"}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response) -> dict:
    failures: dict = request.app.state.login_failures
    key = body.username.casefold()
    count, locked_until = failures.get(key, (0, 0.0))
    if locked_until > time.monotonic():
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    with request.app.state.store.transaction() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?", (body.username,)
        ).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        count += 1
        lock = time.monotonic() + _LOCKOUT_SECONDS if count >= _FAILURE_LIMIT else 0.0
        failures[key] = (0 if lock else count, lock)
        raise HTTPException(401, "Username or password is incorrect.")
    failures.pop(key, None)
    _start_session(request, response, row["id"])
    return {"username": row["username"]}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with request.app.state.store.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest(token),))
    response.delete_cookie(SESSION_COOKIE, path="/", samesite="strict", httponly=True)


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return {"username": user.username}
