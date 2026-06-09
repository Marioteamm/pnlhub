"""Міграція: створює таблицю active_positions якщо не існує."""
import sqlite3, os
db_path = "data/bot.db"
if not os.path.exists(db_path):
    print("❌ БД не знайдена")
else:
    conn = sqlite3.connect(db_path)
    cur  = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='active_positions'")
    if not cur.fetchone():
        cur.execute('''
            CREATE TABLE active_positions (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id       INTEGER NOT NULL REFERENCES users(id),
                exchange      VARCHAR(30) NOT NULL,
                position_id   VARCHAR(100) NOT NULL,
                symbol        VARCHAR(30) NOT NULL,
                position_type VARCHAR(10),
                leverage      INTEGER DEFAULT 1,
                entry_price   NUMERIC(20,8),
                hold_vol      NUMERIC(20,8),
                raw_data      TEXT,
                created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, exchange, position_id)
            )
        ''')
        conn.commit()
        print("✅ Таблиця active_positions створена!")
    else:
        print("✅ Таблиця вже існує")
    
    # Перевіряємо
    cur.execute("SELECT COUNT(*) FROM active_positions")
    print(f"   Записів: {cur.fetchone()[0]}")
    conn.close()
