import time
import logging
import httpx
from fastapi import HTTPException

from app.config import PAUSE, USERS_ATTEMPTS, USERS_TIMEOUT, USERS_URL

logger = logging.getLogger("market-data")

def verify_user_exists(email: str) -> None:
    """Chiama il servizio users con timeout e retry per verificare che l'utente effettivamente esista"""
    url = f"{USERS_URL}/users/{email.lower()}" #creiamo un URL per la richiesta http al servizio get user
    last_error: Exception | None = None

    for attempt in range(1, USERS_ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=USERS_TIMEOUT)
            if response.status_code == 200:
                return
            if response.status_code == 404:
                raise HTTPException(status_code=404, detail="user not found")
            raise HTTPException(status_code=502, detail="unexpected response from users service")
        except HTTPException:
            raise
        except httpx.RequestError as exc:
            last_error = exc
            logger.warning("Attempt %d/%d to reach users failed: %s", attempt, USERS_ATTEMPTS, exc)
            if attempt < USERS_ATTEMPTS:      #sistema di retry con backoff lineare
                time.sleep(PAUSE * attempt)   #ogni tentativo aspetto un po' di più prima di riprovare, con aumento lineare del tempo di attesa

    logger.error("Users service unreachable after %d attempts: %s", USERS_ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="users service unavailable")