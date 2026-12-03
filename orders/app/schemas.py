from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator


class OrderIn(BaseModel):
    email: EmailStr
    symbol: str = Field(min_length=1, max_length=15)
    side: Literal["BUY", "SELL"]
    quantity: int = Field(gt=0)

    @field_validator("side", mode="before")
    @classmethod
    def normalize_side(cls, value: str) -> str:
        if isinstance(value, str):
            return value.upper().strip()
        return value


class OrderOut(BaseModel):
    order_id: str
    email: EmailStr
    symbol: str
    side: str
    quantity: int
    unit_price: float | None
    price_date: date | None
    total_amount: float | None
    status: str
    message: str
    created_at: datetime