import sqlite3, os
db_path = "data/bot.db"
if not os.path.exists(db_path):
    print("DB not found")
else:
    conn = sqlite3.connect(db_path)
    cur  = conn.cursor()
    cur.execute("PRAGMA table_info(exchanges)")
    cols = [r[1] for r in cur.fetchall()]
    if "encrypted_passphrase" not in cols:
        cur.execute("ALTER TABLE exchanges ADD COLUMN encrypted_passphrase TEXT")
        conn.commit()
        print("✅ encrypted_passphrase added!")
    else:
        print("✅ Already exists")
    conn.close()
