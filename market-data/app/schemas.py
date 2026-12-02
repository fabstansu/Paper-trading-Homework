from datetime import date, datetime
from pydantic import BaseModel, EmailStr, Field


class WatchlistIn(BaseModel):
    email: EmailStr
    symbol: str = Field(min_length=1, max_length=15)


class WatchlistOut(BaseModel):
    email: EmailStr
    symbol: str
    added_at: datetime


class CandleOut(BaseModel):
    symbol: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class AveragePriceOut(BaseModel):
    symbol: str
    days_requested: int
    candles_used: int
    average_close: float
    from_date: date
    to_date: date


class RefreshOut(BaseModel):
    updated_symbols: list[str]
    new_candles_inserted: int