"""Міграція: додає колонку notifications_enabled в таблицю users."""
import sqlite3, os
DB = os.path.join(os.path.dirname(__file__), "data", "bot.db")
conn = sqlite3.connect(DB)
cur  = conn.cursor()
cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
if "notifications_enabled" not in cols:
    cur.execute("ALTER TABLE users ADD COLUMN notifications_enabled BOOLEAN DEFAULT 1")
    conn.commit()
    print("✅ notifications_enabled додано")
else:
    print("ℹ️ вже існує")
conn.close()
