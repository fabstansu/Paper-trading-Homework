from datetime import date
import logging
import time

import httpx
from fastapi import HTTPException

from app.config import ATTEMPTS, MARKET_DATA_URL, PAUSE, TIMEOUT

logger = logging.getLogger("orders")


def get_latest_price(symbol: str) -> tuple[float, date] | None:
    """Recupera ultimo prezzo di chiusura e data da market-data. Ritorna 'None' se il simbolo non esiste."""
    url = f"{MARKET_DATA_URL}/prices/{symbol.upper().strip()}/latest"
    last_error: Exception | None = None

    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=TIMEOUT)
            if response.status_code == 200:
                payload = response.json()
                return float(payload["close"]), date.fromisoformat(payload["trade_date"])
            if response.status_code == 404:
                return None
            raise HTTPException(
                status_code=502,
                detail="unexpected response from market-data service",
            )
        except HTTPException:
            raise
        except httpx.RequestError as exc:
            last_error = exc
            logger.warning("Attempt %d/%d to reach market-data failed: %s", attempt, ATTEMPTS, exc)
            if attempt < ATTEMPTS:
                time.sleep(PAUSE * attempt) #backoff lineare anche in questo caso

    logger.error("Market-data service unreachable after %d attempts: %s", ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="market-data service unavailable")