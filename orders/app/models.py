from datetime import date, datetime, timezone
from sqlalchemy import Date, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Order(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(index=True)
    symbol: Mapped[str]
    side: Mapped[str]
    quantity: Mapped[int]
    unit_price: Mapped[float | None] = mapped_column(default=None)
    price_date: Mapped[date | None] = mapped_column(Date, default=None)
    total_amount: Mapped[float | None] = mapped_column(default=None)
    status: Mapped[str]  # "EXECUTED" oppure "REJECTED"
    message: Mapped[str]
    request_key: Mapped[str | None] = mapped_column(unique=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )