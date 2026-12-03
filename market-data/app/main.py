import logging
import time
import httpx
import yfinance as yf
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import PAUSE, USERS_ATTEMPTS, USERS_TIMEOUT, USERS_URL
from app.db import Base, engine, get_session
from app.models import DailyCandle, WatchlistItem
from app.schemas import AveragePriceOut, CandleOut, RefreshOut, WatchlistIn, WatchlistOut
from app.users import verify_user_exists

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("market-data")

Base.metadata.create_all(engine)

app = FastAPI(title="market-data")


def fetch_and_store_candles(symbol: str, session: Session, period: str = "45d") -> int:
    """Scarica le candele giornaliere OHLCV da Yahoo Finance e salva le nuove date in market_db."""
    sym = symbol.upper().strip()
    try:
        df = yf.Ticker(sym).history(period=period, interval="1d")
    except Exception as exc:
        logger.warning("yfinance error for %s: %s", sym, exc)
        existing = session.scalar(select(DailyCandle).where(DailyCandle.symbol == sym).limit(1))
        if existing is not None:
            return 0  # Fallback sui dati già presenti in cache
        raise HTTPException(status_code=503, detail=f"market provider error for {sym}")

    if df is None or df.empty:
        existing = session.scalar(select(DailyCandle).where(DailyCandle.symbol == sym).limit(1))
        if existing is not None:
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
    return inserted

#mi fornisce lo status del servizio: solo se è attivo o meno, senza fare altre operazioni
@app.get("/health") 
def health():
    return {"status": "ok"}

#aggiunge un simbolo alla watchlist dell'utente, scaricando le candele giornaliere degli ultimi 45 giorni se non sono già presenti in cache.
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

#controllo che l'utente esiste prima di ritornare la lista.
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

#non controllo che l'utente esiste prima di rimuovere il simbolo dalla watchlist, perché non è necessario: 
#se l'utente non esiste, non ci sarà alcun simbolo da rimuovere.
@app.delete("/watchlist/{email}/{symbol}", status_code=204)
def remove_from_watchlist(email: str, symbol: str, session: Session = Depends(get_session)):
    item = session.get(WatchlistItem, (email.lower(), symbol.upper().strip()))
    if item is None:
        raise HTTPException(status_code=404, detail="symbol not in watchlist")
    session.delete(item)
    session.commit()


#ritorna l'ultima candela giornaliera disponibile per il simbolo richiesto. Se non è presente in cache, la scarica al volo.
#questo è vantaggioso dato che così faccio meno chiamate a Yahoo Finance, evitando rate limit.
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
    if candle is None:
        # Se il titolo non è ancora in cache, lo scarica al volo
        fetch_and_store_candles(sym, session, period="45d")
        candle = session.scalar(stmt)
        if candle is None:
            raise HTTPException(status_code=404, detail=f"no price found for {sym}")
    return candle

#ritorna la lista delle candele giornaliere degli ultimi N giorni, con N compreso tra 1 e 365.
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
    candles.reverse()  # Ordine cronologico crescente
    return candles

#ritorna la media dei prezzi di chiusura degli ultimi N giorni, con N compreso tra 1 e 365.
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

#aggiorna i prezzi
@app.post("/prices/refresh", response_model=RefreshOut)
def refresh_all_prices(session: Session = Depends(get_session)):
    """Simula l'aggiornamento giornaliero di tutti i simboli seguiti."""
    symbols = list(session.scalars(select(WatchlistItem.symbol).distinct()).all())
    total_inserted = 0
    for sym in symbols:
        total_inserted += fetch_and_store_candles(sym, session, period="5d")
    return RefreshOut(updated_symbols=symbols, new_candles_inserted=total_inserted)