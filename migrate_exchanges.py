"""
Міграція: створює таблицю exchanges і переносить старі API ключі з users.
Запусти один раз: python migrate_exchanges.py
"""
import sqlite3, os

db_path = "data/bot.db"
if not os.path.exists(db_path):
    print("БД не знайдена — міграція не потрібна")
    exit()

conn = sqlite3.connect(db_path)
cur  = conn.cursor()

# Додаємо таблицю exchanges якщо нема
cur.execute("""
    CREATE TABLE IF NOT EXISTS exchanges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name VARCHAR(30) NOT NULL,
        encrypted_api_key TEXT,
        encrypted_api_secret TEXT,
        connected_at DATETIME,
        is_active BOOLEAN DEFAULT 1,
        UNIQUE(user_id, name)
    )
""")

# Додаємо колонку exchange до trades якщо нема
cur.execute("PRAGMA table_info(trades)")
cols = [r[1] for r in cur.fetchall()]
if "exchange" not in cols:
    cur.execute("ALTER TABLE trades ADD COLUMN exchange VARCHAR(30) DEFAULT 'mexc'")
    print("✅ Колонку 'exchange' додано до trades")

# Переносимо старі MEXC ключі з users -> exchanges
cur.execute("PRAGMA table_info(users)")
user_cols = [r[1] for r in cur.fetchall()]
if "encrypted_api_key" in user_cols:
    cur.execute("""
        INSERT OR IGNORE INTO exchanges (user_id, name, encrypted_api_key, encrypted_api_secret, connected_at, is_active)
        SELECT id, 'mexc', encrypted_api_key, encrypted_api_secret, connected_at, 1
        FROM users
        WHERE encrypted_api_key IS NOT NULL
    """)
    migrated = cur.rowcount
    if migrated > 0:
        print(f"✅ Перенесено {migrated} MEXC ключів до таблиці exchanges")

conn.commit()
conn.close()
print("✅ Міграція завершена!")
