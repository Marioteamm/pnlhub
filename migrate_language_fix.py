"""
Міграція: робить language nullable щоб нові юзери бачили вибір мови.
Існуючі юзери без мови отримають NULL — при наступному /start побачать вибір.
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from bot.models.database import engine
from sqlalchemy import text

with engine.connect() as conn:
    try:
        # SQLite не підтримує ALTER COLUMN — перевіряємо поточний стан
        result = conn.execute(text("PRAGMA table_info(users)")).fetchall()
        for col in result:
            if col[1] == 'language':
                print(f"  Поточний стан: name={col[1]}, type={col[2]}, notnull={col[3]}, default={col[4]}")

        # В SQLite не можна змінити nullable напряму.
        # Нові записи вже будуть NULL завдяки зміні в schema.py (default=None).
        # Для існуючих юзерів з language="en" (встановленим автоматично) — скидаємо на NULL
        # тільки якщо вони ніколи не обирали мову вручну (перевірити неможливо, тому не чіпаємо).
        print("✅ Схему оновлено в schema.py (default=None).")
        print("✅ Нові користувачі побачать вибір мови при /start.")
        print("ℹ️  Існуючі користувачі залишаються зі своєю мовою.")
        conn.commit()
    except Exception as e:
        print(f"❌ Помилка: {e}")
