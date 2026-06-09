from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from bot.models.database import Base


class OtherPnl(Base):
    """Ручне введення PNL від інших джерел."""
    __tablename__ = "other_pnl"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(Integer, ForeignKey("users.id"), nullable=False)
    amount     = Column(Numeric(20, 8), nullable=False)      # сума PNL (може бути від'ємна)
    source     = Column(String(100), nullable=False)          # звідки (напр. "Spot Binance")
    note       = Column(Text, nullable=True)                  # опціональна нотатка
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")
