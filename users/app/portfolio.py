import logging
import time

import httpx
from fastapi import HTTPException

from app.config import ATTEMPTS, PAUSE, PORTFOLIO_URL, TIMEOUT

logger = logging.getLogger("users")


def ensure_no_portfolio(email: str) -> None:
    """Verifica che l'utente non abbia un portafoglio aperto prima di cancellarlo."""
    url = f"{PORTFOLIO_URL}/portfolio/{email.lower()}"
    last_error: Exception | None = None

    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=TIMEOUT)
            if response.status_code == 404:
                return  #nessun portfolio aperto = si può procedere all'eliminazione dell'utente
            if response.status_code == 200: #ha trovato un portgfolio aperto = non posso eliminare l'utente
                raise HTTPException(
                    status_code=409,
                    detail="cannot delete user with active portfolio",
                )
            raise HTTPException(
                status_code=502,
                detail="unexpected response from portfolio service",
            )
        except HTTPException:
            raise
        except httpx.RequestError as exc:
            last_error = exc
            logger.warning("Attempt %d/%d to reach portfolio failed: %s", attempt, ATTEMPTS, exc)
            if attempt < ATTEMPTS:
                time.sleep(PAUSE * attempt)

    logger.error("Portfolio service unreachable after %d attempts: %s", ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="portfolio service unavailable")