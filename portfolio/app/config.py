import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://trading:trading@127.0.0.1:5432/portfolio_db"
)
USERS_URL = os.environ.get("USERS_URL", "http://127.0.0.1:8001")

USERS_TIMEOUT = float(os.environ.get("USERS_TIMEOUT", "2.0"))
USERS_ATTEMPTS = int(os.environ.get("USERS_ATTEMPTS", "3"))
PAUSE = float(os.environ.get("PAUSE", "0.5"))

GRPC_PORT = int(os.environ.get("GRPC_PORT", "50051"))
INITIAL_CASH = float(os.environ.get("INITIAL_CASH", "10000.0"))
REPLY_DELAY = float(os.environ.get("REPLY_DELAY", "0"))