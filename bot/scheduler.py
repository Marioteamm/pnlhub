import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from bot.models.database import SessionLocal
from bot.models.schema import User
from bot.services.trade_sync import get_weekly_stats
from bot.services.position_tracker import track_positions

logger = logging.getLogger(__name__)


async def live_position_update(app):
    """
    Кожні 10 секунд:
    - Оновлює live повідомлення з нереалізованим PnL
    - Фіксує закриті позиції
    """
    db = SessionLocal()
    try:
        users = db.query(User).filter_by(is_active=True).all()
        for user in users:
            if not user.is_connected:
                continue
            try:
                await track_positions(db, user, app)
            except Exception as e:
                logger.error(f"Помилка трекінгу {user.telegram_id}: {e}")
    finally:
        db.close()


async def send_weekly_summaries(app):
    """Тижнева статистика — кожного понеділка о 9:00."""
    db = SessionLocal()
    try:
        users = db.query(User).filter_by(is_active=True).all()
        for user in users:
            if not user.is_connected:
                continue
            try:
                stats = get_weekly_stats(db, user.id)
                if stats['total_trades'] == 0:
                    continue
                pnl = stats['total_pnl']
                emoji = "🟢" if pnl > 0 else "🔴"
                await app.bot.send_message(
                    chat_id=user.telegram_id,
                    text=(
                        f"📅 *Тижневий підсумок*\n\n"
                        f"{emoji} *PnL:* `{pnl:+.4f}` USDT\n"
                        f"📊 Угод: {stats['total_trades']} "
                        f"(✅ {stats['winning_trades']} / ❌ {stats['losing_trades']})\n"
                        f"🎯 Виграшів: {stats['win_rate']:.1f}%\n\n"
                        f"/download — Excel файл"
                    ),
                    parse_mode="Markdown"
                )
            except Exception as e:
                logger.error(f"Помилка підсумку {user.telegram_id}: {e}")
    finally:
        db.close()


def setup_scheduler(app) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

    # Live оновлення кожні 10 секунд, паралельні біржі
    scheduler.add_job(
        live_position_update,
        IntervalTrigger(seconds=15),
        args=[app],
        id="live_tracker",
        name="Live PnL оновлення",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )

    # Тижнева статистика
    scheduler.add_job(
        send_weekly_summaries,
        CronTrigger(day_of_week='mon', hour=9, minute=0),
        args=[app],
        id="weekly_summary",
        name="Тижнева статистика",
        replace_existing=True,
    )

    scheduler.start()
    logger.info("✅ Планувальник запущено (live PnL кожні 15 сек)")
    return scheduler
