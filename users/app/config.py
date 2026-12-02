import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://trading:trading@127.0.0.1:5432/users_db"
)
MARKET_DATA_URL = os.environ.get("MARKET_DATA_URL", "http://127.0.0.1:8002")
PORTFOLIO_URL = os.environ.get("PORTFOLIO_URL", "http://127.0.0.1:8003")

TIMEOUT = float(os.environ.get("TIMEOUT", "2.0"))
ATTEMPTS = int(os.environ.get("ATTEMPTS", "3"))
PAUSE = float(os.environ.get("PAUSE", "0.5"))