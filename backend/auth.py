# ABOUTME: Google OAuth2 flow and JWT session management.
# ABOUTME: Handles login URL generation, code exchange, and cookie-based JWT auth.

import hmac
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import Cookie, Header, HTTPException

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

# In production set BACKEND_URL/FRONTEND_URL to the Railway domain.
# Locally these fall back to LOCAL_IP (or localhost).
_host = os.getenv("LOCAL_IP", "localhost")
_backend = os.getenv("BACKEND_URL", f"http://{_host}:8000")
_frontend = os.getenv("FRONTEND_URL", f"http://{_host}:5173")

REDIRECT_URI = f"{_backend}/auth/callback"
FRONTEND_URL = _frontend

JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
COOKIE_NAME = "session"

# Cookies must be Secure when the app is served over HTTPS (Railway), but
# must not be when developing against plain http://localhost.
COOKIE_SECURE = _backend.startswith("https://")

# Empty means "anyone with a Google account", which is fine for a private
# app nobody knows the URL of but not what you want once it is public.
ALLOWED_EMAILS = {
    e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()
}


def login_url() -> str:
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


async def exchange_code(code: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        access_token = token_resp.json()["access_token"]

        user_resp = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        user_resp.raise_for_status()
        return user_resp.json()


def email_allowed(email: str) -> bool:
    return not ALLOWED_EMAILS or email.lower() in ALLOWED_EMAILS


def make_jwt(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(days=30),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_user(
    session: str | None = Cookie(default=None),
    x_admin_token: str | None = Header(default=None),
) -> dict:
    """Resolve the caller from the session cookie, or from an admin API token.

    The token path exists so the app can be driven programmatically (scripts,
    tooling) without a browser session. It fails closed: if ADMIN_API_TOKEN or
    ADMIN_API_USER_ID is unset the header is ignored entirely and behaviour is
    identical to cookie-only auth.
    """
    expected = os.getenv("ADMIN_API_TOKEN")
    token_user = os.getenv("ADMIN_API_USER_ID")
    if x_admin_token and expected and token_user:
        # compare_digest so a wrong token can't be discovered by timing
        if hmac.compare_digest(x_admin_token, expected):
            return {"user_id": int(token_user), "via_token": True}
        raise HTTPException(401, "Invalid admin token")

    if not session:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = jwt.decode(session, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return {"user_id": int(payload["sub"])}
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired")
    except Exception:
        raise HTTPException(401, "Invalid session")
