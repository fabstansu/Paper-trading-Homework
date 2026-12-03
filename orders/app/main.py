import logging
import time
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import REPLY_DELAY
from app.db import Base, engine, get_session
from app.market_data import get_latest_price
from app.models import Order
from app.grpc_client import execute_trade
from app.schemas import OrderIn, OrderOut
from app.users import verify_user_exists

logging.basicConfig(level=logging.INFO)

Base.metadata.create_all(engine)

app = FastAPI(title="orders")


def find_by_key(session: Session, key: str | None) -> Order | None:
    if key is None:
        return None
    return session.scalars(select(Order).where(Order.request_key == key)).first()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/orders", response_model=OrderOut, status_code=201)
def create_order(
    data: OrderIn,
    session: Session = Depends(get_session),
    idempotency_key: str | None = Header(default=None),
):
    # 1. Controllo idempotenza prima di qualsiasi chiamata esterna
    done = find_by_key(session, idempotency_key)
    if done is not None:
        return done

    clean_email = data.email.lower()
    sym = data.symbol.upper().strip()

    # Rilascio della connessione DB prima delle chiamate di rete
    session.close()

    # 2. Verifica esistenza utente su users
    verify_user_exists(clean_email)

    # 3. Recupero ultimo prezzo da market-data
    price_info = get_latest_price(sym)
    order_id = str(uuid.uuid4())

    if price_info is None:
        order = Order(
            order_id=order_id,
            email=clean_email,
            symbol=sym,
            side=data.side,
            quantity=data.quantity,
            unit_price=None,
            price_date=None,
            total_amount=None,
            status="REJECTED",
            message=f"no market data found for symbol {sym}",
            request_key=idempotency_key,
        )
    else:
        unit_price, price_date = price_info
        total_amount = round(data.quantity * unit_price, 4)

        # 4. Esecuzione atomica su portfolio via gRPC
        trade_res = execute_trade(
            order_id=order_id,
            email=clean_email,
            symbol=sym,
            side=data.side,
            quantity=data.quantity,
            unit_price=unit_price,
        )
        order_status = "EXECUTED" if trade_res.status == 0 else "REJECTED"

        order = Order(
            order_id=order_id,
            email=clean_email,
            symbol=sym,
            side=data.side,
            quantity=data.quantity,
            unit_price=unit_price,
            price_date=price_date,
            total_amount=total_amount,
            status=order_status,
            message=trade_res.message,
            request_key=idempotency_key,
        )

    # 5. Salvataggio esito in orders_db con gestione race condition su idempotency_key
    session.add(order)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        done = find_by_key(session, idempotency_key)
        if done is not None:
            return done
        raise HTTPException(status_code=409, detail="duplicate order")

    session.refresh(order)
    time.sleep(REPLY_DELAY)
    return order


@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str, session: Session = Depends(get_session)):
    order = session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return order


@app.get("/orders", response_model=list[OrderOut])
def list_orders(
    email: str | None = Query(default=None),
    session: Session = Depends(get_session),
):
    stmt = select(Order).order_by(desc(Order.created_at))
    if email is not None:
        clean_email = email.lower()
        session.close()
        verify_user_exists(clean_email)
        stmt = stmt.where(Order.email == clean_email)
    return session.scalars(stmt).all()