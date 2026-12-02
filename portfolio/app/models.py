from datetime import datetime, timezone
from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Wallet(Base):
    __tablename__ = "wallets"

    email: Mapped[str] = mapped_column(primary_key=True)
    cash_balance: Mapped[float]
    request_key: Mapped[str | None] = mapped_column(unique=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class Holding(Base):
    __tablename__ = "holdings"

    email: Mapped[str] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(primary_key=True)
    quantity: Mapped[int]
    avg_buy_price: Mapped[float]


class ProcessedOrder(Base):
    __tablename__ = "processed_orders"

    order_id: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[int]
    message: Mapped[str]
    new_cash_balance: Mapped[float]
    new_quantity: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )