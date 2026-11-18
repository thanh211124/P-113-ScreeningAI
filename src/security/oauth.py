"""Google OAuth token verification utility."""

from __future__ import annotations

import logging
from typing import Any

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from src.config import get_settings

logger = logging.getLogger(__name__)


def verify_google_id_token(token: str) -> dict[str, Any]:
    """Verify Google ID token against Google's public certificates.

    Returns decoded claims:
    - sub: Google User ID
    - email: User's email
    - email_verified: boolean
    - name: User's display name
    - picture: Avatar URL
    """
    settings = get_settings()
    request = google_requests.Request()

    audience = settings.google_client_id.strip() or None

    try:
        payload = id_token.verify_oauth2_token(token, request, audience=audience)
    except Exception as exc:
        logger.warning("Google ID token verification failed: %s", exc)
        raise ValueError("INVALID_GOOGLE_TOKEN") from exc

    issuer = payload.get("iss", "")
    if issuer not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("INVALID_GOOGLE_ISSUER")

    email = payload.get("email")
    if not email:
        raise ValueError("MISSING_GOOGLE_EMAIL")

    if not payload.get("email_verified", False):
        raise ValueError("GOOGLE_EMAIL_NOT_VERIFIED")

    return payload
