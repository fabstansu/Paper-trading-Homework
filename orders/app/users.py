import logging
import time

import httpx
from fastapi import HTTPException

from app.config import ATTEMPTS, PAUSE, TIMEOUT, USERS_URL

logger = logging.getLogger("orders")


def verify_user_exists(email: str) -> None:
    """Chiama il servizio users con timeout e retry per verificare che l'utente esista."""
    url = f"{USERS_URL}/users/{email.lower()}"
    last_error: Exception | None = None

    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=TIMEOUT)
            if response.status_code == 200:
                return
            if response.status_code == 404:
                raise HTTPException(status_code=404, detail="user not found")
            raise HTTPException(
                status_code=502,
                detail="unexpected response from users service",
            )
        except HTTPException:
            raise
        except httpx.RequestError as exc:
            last_error = exc
            logger.warning("Attempt %d/%d to reach users failed: %s", attempt, ATTEMPTS, exc)
            if attempt < ATTEMPTS:
                time.sleep(PAUSE * attempt)

    logger.error("Users service unreachable after %d attempts: %s", ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="users service unavailable")