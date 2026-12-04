import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import yfinance as yf
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base, engine, get_session
from app.models import DailyCandle, WatchlistItem
from app.schemas import AveragePriceOut, CandleOut, RefreshOut, WatchlistIn, WatchlistOut
from app.users import verify_user_exists

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("market-data")

REFRESH_INTERVAL_SECONDS = 24 * 60 * 60  # 24 ore
last_fetched: dict[str, datetime] = {}

Base.metadata.create_all(engine)


def fetch_and_store_candles(symbol: str, session: Session, period: str = "45d") -> int:
    """Scarica le candele giornaliere OHLCV da Yahoo Finance e salva le nuove date in market_db."""
    sym = symbol.upper().strip()
    now = datetime.now(timezone.utc)

    try:
        df = yf.Ticker(sym).history(period=period, interval="1d")
    except Exception as exc:
        logger.warning("yfinance error for %s: %s", sym, exc)
        existing = session.scalar(select(DailyCandle).where(DailyCandle.symbol == sym).limit(1))
        if existing is not None:
            # Evita richieste ripetute ravvicinate durante un disservizio (riprova dopo 1 ora)
            last_fetched[sym] = now - timedelta(hours=23)
            return 0
        raise HTTPException(status_code=503, detail=f"market provider error for {sym}")

    if df is None or df.empty:
        existing = session.scalar(select(DailyCandle).where(DailyCandle.symbol == sym).limit(1))
        if existing is not None:
            last_fetched[sym] = now - timedelta(hours=23)  
            return 0
        raise HTTPException(status_code=404, detail=f"no market data found for symbol {sym}")

    # Prende al massimo gli ultimi 30 giorni
    df = df.tail(30)
    inserted = 0

    for idx, row in df.iterrows():
        t_date = idx.date()
        already_present = session.get(DailyCandle, (sym, t_date))
        if already_present is None:
            candle = DailyCandle(
                symbol=sym,
                trade_date=t_date,
                open=round(float(row["Open"]), 4),
                high=round(float(row["High"]), 4),
                low=round(float(row["Low"]), 4),
                close=round(float(row["Close"]), 4),
                volume=int(row["Volume"]),
            )
            session.add(candle)
            inserted += 1

    session.commit()
    last_fetched[sym] = now
    return inserted


def refresh_tracked_symbols(session: Session) -> tuple[list[str], int]:
    """Aggiorna tutti i simboli presenti in watchlist o già salvati in cache(sono presenti in daily_candles, ma NON in watchlist)."""
    watchlist_syms = set(session.scalars(select(WatchlistItem.symbol).distinct()).all())
    cached_syms = set(session.scalars(select(DailyCandle.symbol).distinct()).all())
    symbols = sorted(watchlist_syms | cached_syms)

    total_inserted = 0
    for i, sym in enumerate(symbols):
        if i > 0:
            time.sleep(0.5)  # Pausa tra le chiamate per evitare rate limit su Yahoo Finance
        total_inserted += fetch_and_store_candles(sym, session, period="5d")

    return symbols, total_inserted


async def periodic_refresh_loop():
    """Task in background che aggiorna automaticamente i prezzi ogni 24 ore."""
    await asyncio.sleep(5)  # Attende il completamento dell'avvio del servizio
    while True:
        try:
            def _run_job():
                with Session(engine) as session:
                    return refresh_tracked_symbols(session)

            symbols, inserted = await asyncio.to_thread(_run_job)
            logger.info("Scheduled 24h refresh completato: symbols=%s, new_candles=%d", symbols, inserted)
        except Exception as exc:
            logger.error("Errore durante il refresh periodico: %s", exc)

        await asyncio.sleep(REFRESH_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(periodic_refresh_loop())
    yield
    task.cancel()


app = FastAPI(title="market-data", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/watchlist", response_model=WatchlistOut, status_code=201)
def add_to_watchlist(data: WatchlistIn, session: Session = Depends(get_session)):
    email = data.email.lower()
    symbol = data.symbol.upper().strip()

    verify_user_exists(email)
    fetch_and_store_candles(symbol, session, period="45d")

    item = WatchlistItem(email=email, symbol=symbol)
    session.add(item)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="symbol already in watchlist")

    session.refresh(item)
    return item


@app.get("/watchlist/{email}", response_model=list[WatchlistOut])
def get_watchlist(email: str, session: Session = Depends(get_session)):
    clean_email = email.lower()
    verify_user_exists(clean_email)
    stmt = (
        select(WatchlistItem)
        .where(WatchlistItem.email == clean_email)
        .order_by(WatchlistItem.added_at)
    )
    return session.scalars(stmt).all()


@app.delete("/watchlist/{email}/{symbol}", status_code=204)
def remove_from_watchlist(email: str, symbol: str, session: Session = Depends(get_session)):
    item = session.get(WatchlistItem, (email.lower(), symbol.upper().strip()))
    if item is None:
        raise HTTPException(status_code=404, detail="symbol not in watchlist")
    session.delete(item)
    session.commit()


@app.get("/prices/{symbol}/latest", response_model=CandleOut)
def get_latest_price(symbol: str, session: Session = Depends(get_session)):
    sym = symbol.upper().strip()
    stmt = (
        select(DailyCandle)
        .where(DailyCandle.symbol == sym)
        .order_by(desc(DailyCandle.trade_date))
        .limit(1)
    )
    candle = session.scalar(stmt)
    now = datetime.now(timezone.utc)
    fetched_at = last_fetched.get(sym)
    is_expired = (
        fetched_at is None
        or (now - fetched_at).total_seconds() >= REFRESH_INTERVAL_SECONDS
    )

    if candle is None:
        # Titolo non ancora in cache: scarica subito lo storico recente
        fetch_and_store_candles(sym, session, period="45d")
        candle = session.scalar(stmt)
        if candle is None:
            raise HTTPException(status_code=404, detail=f"no price found for {sym}")
    elif is_expired:
        # Titolo già presente ma non verificato nelle ultime 24 ore: aggiorna con fallback su cache
        fetch_and_store_candles(sym, session, period="5d")
        candle = session.scalar(stmt)

    return candle


@app.get("/prices/{symbol}/history", response_model=list[CandleOut])
def get_price_history(
    symbol: str,
    days: int = Query(default=30, ge=1, le=365),
    session: Session = Depends(get_session),
):
    sym = symbol.upper().strip()
    stmt = (
        select(DailyCandle)
        .where(DailyCandle.symbol == sym)
        .order_by(desc(DailyCandle.trade_date))
        .limit(days)
    )
    candles = list(session.scalars(stmt).all())
    if not candles:
        raise HTTPException(status_code=404, detail=f"no historical data for {sym}")
    candles.reverse()
    return candles


@app.get("/prices/{symbol}/average", response_model=AveragePriceOut)
def get_average_price(
    symbol: str,
    days: int = Query(default=30, ge=1, le=365),
    session: Session = Depends(get_session),
):
    sym = symbol.upper().strip()
    stmt = (
        select(DailyCandle)
        .where(DailyCandle.symbol == sym)
        .order_by(desc(DailyCandle.trade_date))
        .limit(days)
    )
    candles = list(session.scalars(stmt).all())
    if not candles:
        raise HTTPException(status_code=404, detail=f"no historical data for {sym}")

    avg_close = sum(c.close for c in candles) / len(candles)
    return AveragePriceOut(
        symbol=sym,
        days_requested=days,
        candles_used=len(candles),
        average_close=round(avg_close, 4),
        from_date=candles[-1].trade_date,
        to_date=candles[0].trade_date,
    )


@app.post("/prices/refresh", response_model=RefreshOut)
def refresh_all_prices(session: Session = Depends(get_session)):
    """Forza manualmente l'aggiornamento di tutti i simboli seguiti o in cache."""
    symbols, total_inserted = refresh_tracked_symbols(session)
    return RefreshOut(updated_symbols=symbols, new_candles_inserted=total_inserted)