from datetime import datetime
from sqlalchemy import (
    Column, Integer, BigInteger, String, Boolean,
    DateTime, Numeric, Text, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import relationship
from bot.models.database import Base


class User(Base):
    __tablename__ = "users"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id  = Column(BigInteger, unique=True, nullable=False)
    username     = Column(String(100), nullable=True)
    first_name   = Column(String(100), nullable=True)
    language               = Column(String(5), default=None, nullable=True)
    last_sync              = Column(DateTime, nullable=True)
    is_active              = Column(Boolean, default=True)
    notifications_enabled  = Column(Boolean, default=True)
    created_at             = Column(DateTime, default=datetime.utcnow)

    exchanges        = relationship("Exchange", back_populates="user", cascade="all, delete-orphan")
    trades           = relationship("Trade", back_populates="user", cascade="all, delete-orphan")
    weekly_summaries = relationship("WeeklySummary", back_populates="user", cascade="all, delete-orphan")

    @property
    def lang(self) -> str:
        return self.language or "en"

    def get_exchange(self, name: str):
        for ex in self.exchanges:
            if ex.name == name and ex.is_active:
                return ex
        return None

    @property
    def connected_exchanges(self) -> list:
        return [ex for ex in self.exchanges if ex.is_active]

    @property
    def is_connected(self) -> bool:
        return len(self.connected_exchanges) > 0


class Exchange(Base):
    __tablename__ = "exchanges"

    id                    = Column(Integer, primary_key=True, autoincrement=True)
    user_id               = Column(Integer, ForeignKey("users.id"), nullable=False)
    name                  = Column(String(30), nullable=False)   # mexc/binance/okx/bingx/gate
    encrypted_api_key     = Column(Text, nullable=True)
    encrypted_api_secret  = Column(Text, nullable=True)
    encrypted_passphrase  = Column(Text, nullable=True)          # тільки для OKX
    connected_at          = Column(DateTime, nullable=True)
    is_active             = Column(Boolean, default=True)

    user = relationship("User", back_populates="exchanges")

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_user_exchange"),
    )


class Trade(Base):
    __tablename__ = "trades"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    user_id       = Column(Integer, ForeignKey("users.id"), nullable=False)
    exchange      = Column(String(30), nullable=False, default="mexc")
    trade_id      = Column(String(100), nullable=False)
    date          = Column(DateTime, nullable=False)
    pair          = Column(String(30), nullable=False)
    position_type = Column(String(10), nullable=True)
    margin_type   = Column(String(20), nullable=True)
    leverage      = Column(Integer, nullable=True, default=1)
    entry_price   = Column(Numeric(20, 8), nullable=True)
    exit_price    = Column(Numeric(20, 8), nullable=True)
    amount        = Column(Numeric(20, 8), nullable=True)
    profit_loss   = Column(Numeric(20, 8), nullable=True, default=0)
    fees          = Column(Numeric(20, 8), nullable=True, default=0)
    total_pnl     = Column(Numeric(20, 8), nullable=True, default=0)
    raw_data      = Column(Text, nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="trades")

    __table_args__ = (
        UniqueConstraint("user_id", "exchange", "trade_id", name="uq_user_exchange_trade"),
    )


class WeeklySummary(Base):
    __tablename__ = "weekly_summaries"

    id             = Column(Integer, primary_key=True, autoincrement=True)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    week_start     = Column(DateTime, nullable=False)
    week_end       = Column(DateTime, nullable=False)
    total_pnl      = Column(Numeric(20, 8), default=0)
    total_trades   = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades  = Column(Integer, default=0)
    created_at     = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="weekly_summaries")


class RequiredChannel(Base):
    """Обов'язкові канали для доступу до бота (бот має бути адміном каналу)."""
    __tablename__ = "required_channels"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    channel_id   = Column(String(80), nullable=False, unique=True)  # -100... або @username
    title        = Column(String(200), nullable=True)
    invite_link  = Column(String(500), nullable=True)
    sort_order   = Column(Integer, default=0)
    is_active    = Column(Boolean, default=True)
    created_at   = Column(DateTime, default=datetime.utcnow)


class ActivePosition(Base):
    """Зберігає відкриті позиції в БД для відновлення після перезапуску."""
    __tablename__ = "active_positions"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    user_id      = Column(Integer, ForeignKey("users.id"), nullable=False)
    exchange     = Column(String(30), nullable=False)
    position_id  = Column(String(100), nullable=False)  # positionId з біржі
    symbol       = Column(String(30), nullable=False)
    position_type = Column(String(10), nullable=True)   # LONG / SHORT
    leverage     = Column(Integer, default=1)
    entry_price  = Column(Numeric(20, 8), nullable=True)
    hold_vol     = Column(Numeric(20, 8), nullable=True)
    raw_data     = Column(Text, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "exchange", "position_id", name="uq_active_pos"),
    )
