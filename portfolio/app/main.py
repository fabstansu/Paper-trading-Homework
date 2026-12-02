import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import INITIAL_CASH, REPLY_DELAY
from app.db import Base, engine, get_session
from app.grpc_server import start_grpc_server
from app.models import Holding, Wallet
from app.schemas import HoldingOut, PortfolioIn, PortfolioOut
from app.users import verify_user_exists

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    grpc_server = start_grpc_server()
    yield
    grpc_server.stop(grace=5)


app = FastAPI(title="portfolio", lifespan=lifespan)


def find_by_key(session: Session, key: str | None) -> Wallet | None:
    if key is None:
        return None
    return session.scalars(select(Wallet).where(Wallet.request_key == key)).first()


def build_portfolio_out(session: Session, wallet: Wallet) -> PortfolioOut:
    stmt = (
        select(Holding)
        .where(Holding.email == wallet.email, Holding.quantity > 0)
        .order_by(Holding.symbol)
    )
    holdings = session.scalars(stmt).all()
    return PortfolioOut(
        email=wallet.email,
        cash_balance=round(wallet.cash_balance, 2),
        created_at=wallet.created_at,
        holdings=[
            HoldingOut(
                symbol=h.symbol,
                quantity=h.quantity,
                avg_buy_price=round(h.avg_buy_price, 4),
            )
            for h in holdings
        ],
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/portfolio", response_model=PortfolioOut, status_code=201)
def create_portfolio(
    data: PortfolioIn,
    session: Session = Depends(get_session),
    idempotency_key: str | None = Header(default=None),
):
    done = find_by_key(session, idempotency_key)
    if done is not None:
        return build_portfolio_out(session, done)

    clean_email = data.email.lower()
    session.close()
    verify_user_exists(clean_email)

    wallet = Wallet(
        email=clean_email,
        cash_balance=INITIAL_CASH,
        request_key=idempotency_key,
    )
    session.add(wallet)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        done = find_by_key(session, idempotency_key)
        if done is not None:
            return build_portfolio_out(session, done)
        raise HTTPException(status_code=409, detail="portfolio already exists")

    session.refresh(wallet)
    time.sleep(REPLY_DELAY)
    return build_portfolio_out(session, wallet)


@app.get("/portfolio/{email}", response_model=PortfolioOut)
def get_portfolio(email: str, session: Session = Depends(get_session)):
    clean_email = email.lower()
    session.close()
    verify_user_exists(clean_email)

    wallet = session.get(Wallet, clean_email)
    if wallet is None:
        raise HTTPException(status_code=404, detail="portfolio not found")

    return build_portfolio_out(session, wallet)


@app.delete("/portfolio/{email}", status_code=204)
def delete_portfolio(email: str, session: Session = Depends(get_session)):
    clean_email = email.lower()
    wallet = session.get(Wallet, clean_email)
    if wallet is None:
        raise HTTPException(status_code=404, detail="portfolio not found")

    session.execute(delete(Holding).where(Holding.email == clean_email))
    session.delete(wallet)
    session.commit()