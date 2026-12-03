import logging
import sys
import time
from pathlib import Path

import grpc
from fastapi import HTTPException

GENERATED_DIR = Path(__file__).resolve().parent.parent / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import portfolio_pb2  # type: ignore
import portfolio_pb2_grpc  # type: ignore
from app.config import ATTEMPTS, GRPC_TIMEOUT, PAUSE, PORTFOLIO_GRPC_TARGET

logger = logging.getLogger("orders")


def execute_trade(
    order_id: str,
    email: str,
    symbol: str,
    side: str,
    quantity: int,
    unit_price: float,
) -> portfolio_pb2.TradeResponse:
    """Invoca ExecuteTrade su portfolio via gRPC con retry idempotente tramite order_id."""
    request = portfolio_pb2.TradeRequest(
        order_id=order_id,
        email=email,
        symbol=symbol,
        side=side,
        quantity=quantity,
        unit_price=unit_price,
    )
    last_error: grpc.RpcError | None = None

    for attempt in range(1, ATTEMPTS + 1):
        try:
            with grpc.insecure_channel(PORTFOLIO_GRPC_TARGET) as channel:
                stub = portfolio_pb2_grpc.PortfolioServiceStub(channel)
                return stub.ExecuteTrade(request, timeout=GRPC_TIMEOUT)
        except grpc.RpcError as exc:
            if exc.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                last_error = exc
                logger.warning(
                    "Attempt %d/%d to reach portfolio gRPC failed (%s): %s",
                    attempt,
                    ATTEMPTS,
                    exc.code().name,
                    exc.details(),
                )
                if attempt < ATTEMPTS:
                    time.sleep(PAUSE * attempt)
                continue
            logger.error("Unexpected gRPC error from portfolio: %s", exc)
            raise HTTPException(
                status_code=502,
                detail=f"portfolio gRPC error: {exc.details()}",
            )

    logger.error("Portfolio gRPC unreachable after %d attempts: %s", ATTEMPTS, last_error)
    raise HTTPException(status_code=503, detail="portfolio service unavailable")