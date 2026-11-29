import sqlite3
from datetime import date, timedelta 

DB_PATH = "nakama.db"

def get_conn():
    return sqlite3.connect(DB_PATH)

def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_stats (
                day TEXT PRIMARY KEY,
                water_count INTEGER DEFAULT 0,
                streak INTEGER DEFAULT 1
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fact TEXT UNIQUE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

def set_settings(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(value))
        )

def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
    return row[0] if row else default 

def is_first_boot() -> bool:
    return get_setting("setup_done") != "true"

def check_in_today() -> tuple[int, int]:
    """Update daily streak and returns (streak, water_count) for today."""
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    with get_conn() as conn:
        row = conn.execute(
            "SELECT streak, water_count FROM daily_stats WHERE day = ?", (today,)
        ).fetchone()
        if row:
            return row[0], row[1]

        prev = conn.execute(
            "SELECT streak FROM daily_stats WHERE day = ?", (yesterday,)
        ).fetchone()
        if row:
            return row[0], row[1]

        prev = conn.execute(
            "SELECT streak FROM daily_stats WHERE day = ?", (yesterday,)
        ).fetchone()
        new_streak = (prev[0] + 1) if prev else 1

        conn.execute(
            "INSERT INTO daily_stats (day, water_count, streak) VALUE (?, 0, ?)",
            (today, new_streak)
        )
        return new_streak, 0 

def add_water() -> int:
    today = date.today().isoformat()
    check_in_today()
    with get_conn() as conn:
        conn.execute(
            "UPDATE daily_stats SET water_count = water_count + 1 WHERE day = ?",
            (today,)
        )
        count = conn.execute(
            "SELECT water_count FROM daily_stats WHERE day = ?", (today,)
        ).fetchone()[0]
    return count 

def save_memory(fact: str):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO memories (fact) VALUE (?)", (fact.strip(),))

def get_memories() -> list[str]:
    with get_conn as conn:
        rows = conn.execute("SELECT fact FROM memories").fetchall()
    return [r[0] for r in rows]

if __name__ == "__main__":
    init_db()
    print("First boot?", is_first_boot())
    set_settings("user_name", "TestUser")
    set_settings("water_reminder", "off")
    print("Saved name:", get_setting("user_name"))
    print("Water reminder:", get_setting("water_reminder"))