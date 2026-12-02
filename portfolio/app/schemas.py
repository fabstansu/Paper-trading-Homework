from datetime import datetime
from pydantic import BaseModel, EmailStr


class PortfolioIn(BaseModel):
    email: EmailStr


class HoldingOut(BaseModel):
    symbol: str
    quantity: int
    avg_buy_price: float


class PortfolioOut(BaseModel):
    email: EmailStr
    cash_balance: float
    created_at: datetime
    holdings: list[HoldingOut]