"""
Міграція: додає колонку language до таблиці users якщо її немає.
Запусти один раз: python migrate_lang.py
"""
import sqlite3
import os

db_path = "data/bot.db"
if not os.path.exists(db_path):
    print("БД не знайдено — міграція не потрібна (буде створена автоматично)")
else:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(users)")
    columns = [row[1] for row in cursor.fetchall()]
    if "language" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN language VARCHAR(5) DEFAULT 'en'")
        conn.commit()
        print("✅ Колонку 'language' додано!")
    else:
        print("✅ Колонка 'language' вже існує")
    conn.close()
