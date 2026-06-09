import logging

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

logger = logging.getLogger(__name__)

DATABASE_URL = "sqlite:///data/bot.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(engine, "connect")
def _sqlite_wal(dbapi_conn, connection_record):  # noqa: ARG001
    """WAL — менше блокувань при паралельних записах (кілька бірж у /sync)."""
    if "sqlite" in DATABASE_URL:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """Генератор сесії БД."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Ініціалізація бази даних — створення таблиць."""
    from bot.models.schema import User, Trade, WeeklySummary, ActivePosition, RequiredChannel  # noqa
    from bot.models.other_pnl_schema import OtherPnl  # noqa: F401 — реєстрація таблиці
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_trades_user_exchange "
                "ON trades (user_id, exchange)"
            )
        )
    logger.info("Database initialized (SQLite).")
