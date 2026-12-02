import logging
import sys
from concurrent import futures
from pathlib import Path

import grpc
from fastapi import HTTPException

GENERATED_DIR = Path(__file__).resolve().parent.parent / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import portfolio_pb2  # type: ignore
import portfolio_pb2_grpc  # type: ignore
from app.config import GRPC_PORT
from app.db import SessionLocal
from app.models import Holding, ProcessedOrder, Wallet
from app.users import verify_user_exists

logger = logging.getLogger("portfolio")


class PortfolioServicer(portfolio_pb2_grpc.PortfolioServiceServicer):
    def ExecuteTrade(self, request, context):
        clean_email = request.email.lower().strip()
        sym = request.symbol.upper().strip()
        side = request.side.upper().strip()

        # 1. Verifica che l'utente esista su users (fuori dalla transazione DB)
        try:
            verify_user_exists(clean_email)
        except HTTPException as exc:
            if exc.status_code == 404:
                return portfolio_pb2.TradeResponse(
                    status=1,
                    message="user not found",
                    new_cash_balance=0.0,
                    new_quantity=0,
                )
            context.abort(grpc.StatusCode.UNAVAILABLE, exc.detail)

        with SessionLocal() as session:
            try:
                # 2. Controllo veloce idempotenza
                existing = session.get(ProcessedOrder, request.order_id)
                if existing is not None:
                    return portfolio_pb2.TradeResponse(
                        status=existing.status,
                        message=existing.message,
                        new_cash_balance=existing.new_cash_balance,
                        new_quantity=existing.new_quantity,
                    )

                # 3. Lock sul portafoglio dell'utente per serializzare richieste concorrenti
                wallet = session.get(Wallet, clean_email, with_for_update=True)
                if wallet is None:
                    return portfolio_pb2.TradeResponse(
                        status=1,
                        message="portfolio not found",
                        new_cash_balance=0.0,
                        new_quantity=0,
                    )

                # 4. Ricontrollo idempotenza dopo aver acquisito il lock
                existing = session.get(ProcessedOrder, request.order_id)
                if existing is not None:
                    return portfolio_pb2.TradeResponse(
                        status=existing.status,
                        message=existing.message,
                        new_cash_balance=existing.new_cash_balance,
                        new_quantity=existing.new_quantity,
                    )

                holding = session.get(Holding, (clean_email, sym), with_for_update=True)
                current_qty = holding.quantity if holding is not None else 0

                if request.quantity <= 0 or request.unit_price <= 0:
                    status, message = 1, "quantity and unit_price must be positive"
                    new_cash, new_qty = wallet.cash_balance, current_qty

                elif side == "BUY":
                    total_cost = round(request.quantity * request.unit_price, 4)
                    if wallet.cash_balance < total_cost:
                        status = 1
                        message = f"insufficient funds: required {total_cost:.2f}, available {wallet.cash_balance:.2f}"
                        new_cash, new_qty = wallet.cash_balance, current_qty
                    else:
                        wallet.cash_balance = round(wallet.cash_balance - total_cost, 4)
                        if holding is None:
                            holding = Holding(
                                email=clean_email,
                                symbol=sym,
                                quantity=request.quantity,
                                avg_buy_price=round(request.unit_price, 4),
                            )
                            session.add(holding)
                        else:
                            total_shares = holding.quantity + request.quantity
                            holding.avg_buy_price = round(
                                ((holding.quantity * holding.avg_buy_price) + total_cost) / total_shares,
                                4,
                            )
                            holding.quantity = total_shares
                        status, message = 0, f"bought {request.quantity} {sym}"
                        new_cash, new_qty = wallet.cash_balance, holding.quantity

                elif side == "SELL":
                    if holding is None or holding.quantity < request.quantity:
                        status = 1
                        message = f"insufficient shares for {sym}: required {request.quantity}, owned {current_qty}"
                        new_cash, new_qty = wallet.cash_balance, current_qty
                    else:
                        proceeds = round(request.quantity * request.unit_price, 4)
                        wallet.cash_balance = round(wallet.cash_balance + proceeds, 4)
                        holding.quantity -= request.quantity
                        status, message = 0, f"sold {request.quantity} {sym}"
                        new_cash, new_qty = wallet.cash_balance, holding.quantity

                else:
                    status, message = 1, f"invalid side: {side}"
                    new_cash, new_qty = wallet.cash_balance, current_qty

                session.add(
                    ProcessedOrder(
                        order_id=request.order_id,
                        status=status,
                        message=message,
                        new_cash_balance=new_cash,
                        new_quantity=new_qty,
                    )
                )
                session.commit()

                return portfolio_pb2.TradeResponse(
                    status=status,
                    message=message,
                    new_cash_balance=new_cash,
                    new_quantity=new_qty,
                )
            except Exception as exc:
                session.rollback()
                logger.exception("Error during ExecuteTrade")
                context.abort(grpc.StatusCode.INTERNAL, f"database error: {exc}")


def start_grpc_server(port: int = GRPC_PORT) -> grpc.Server:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    portfolio_pb2_grpc.add_PortfolioServiceServicer_to_server(PortfolioServicer(), server)
    server.add_insecure_port(f"0.0.0.0:{port}")
    server.start()
    logger.info("gRPC Portfolio server started on port %d", port)
    return server