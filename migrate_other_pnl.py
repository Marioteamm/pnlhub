"""Міграція: створює таблицю other_pnl якщо її немає."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from bot.models.database import engine, Base
from bot.models.schema import User, Exchange, Trade, WeeklySummary, ActivePosition  # noqa
from bot.models.other_pnl_schema import OtherPnl  # noqa

Base.metadata.create_all(engine)
print("✅ Таблиця other_pnl створена (або вже існує).")
