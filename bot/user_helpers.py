"""Спільні helper-функції для роботи з User у handlers."""

from bot.models.schema import User


def get_or_create_user(db, tg_user, *, default_language: str | None = None) -> User:
    """Повертає існуючого користувача або створює нового."""
    user = db.query(User).filter_by(telegram_id=tg_user.id).first()
    if not user:
        user = User(
            telegram_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name,
            language=default_language,
        )
        db.add(user)
        db.commit()
    return user
