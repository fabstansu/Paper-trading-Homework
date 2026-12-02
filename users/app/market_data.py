import logging
import time

import httpx
from fastapi import HTTPException

from app.config import ATTEMPTS, MARKET_DATA_URL, PAUSE, TIMEOUT

logger = logging.getLogger("users")


def ensure_no_watchlist(email: str) -> None:
    """Verifica che l'utente non abbia titoli in watchlist prima di cancellarlo."""
    url = f"{MARKET_DATA_URL}/watchlist/{email.lower()}"
    last_error: Exception | None = None

    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=TIMEOUT)
            if response.status_code == 200:
                if response.json():  # lista non vuota -> watchlist attiva
                    raise HTTPException(
                        status_code=409,
                        detail="cannot delete user with active watchlist",
                    )
                return  # lista vuota -> nessuna watchlist, si può procedere
            raise HTTPException(
                status_code=502,
                detail="unexpected response from market-data service",
            )
        except HTTPException:
            raise
        except httpx.RequestError as exc:
            last_error = exc
            logger.warning("Attempt %d/%d to reach market-data failed: %s", attempt, ATTEMPTS, exc)
            if attempt < ATTEMPTS:          #sistema di retry con backoff lineare
                time.sleep(PAUSE * attempt) #ogni tentativo aspetto un po' di più prima di riprovare, con aumento lineare del tempo di attesa

    logger.error("Market-data service unreachable after %d attempts: %s", ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="market-data service unavailable")