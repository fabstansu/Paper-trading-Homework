import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://trading:trading@127.0.0.1:5432/orders_db",
)
USERS_URL = os.environ.get("USERS_URL", "http://127.0.0.1:8001")
MARKET_DATA_URL = os.environ.get("MARKET_DATA_URL", "http://127.0.0.1:8002")
PORTFOLIO_GRPC_TARGET = os.environ.get("PORTFOLIO_GRPC_TARGET", "127.0.0.1:50051")

TIMEOUT = float(os.environ.get("TIMEOUT", "2.0"))
GRPC_TIMEOUT = float(os.environ.get("GRPC_TIMEOUT", "3.0"))
ATTEMPTS = int(os.environ.get("ATTEMPTS", "3"))
PAUSE = float(os.environ.get("PAUSE", "0.5"))
REPLY_DELAY = float(os.environ.get("REPLY_DELAY", "0"))