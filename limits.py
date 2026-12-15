"""Kunlik yuklash limiti (Aqilli Qidiruv). Hisob alohida limits.db faylida saqlanadi."""
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import config
except ImportError:
    config = None

try:
    import promo  # kanal tugmasi (promo_topar.py o'rnatgan bo'lsa)
except ImportError:
    promo = None

logger = logging.getLogger("topar_ai.limits")

DB_FILE = Path(__file__).resolve().parent / "limits.db"
TZ = timezone(timedelta(hours=5))  # O'zbekiston vaqti: limit 00:00 da yangilanadi


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


DAILY_LIMIT = _int_env("DAILY_LIMIT", 20)
ADMIN_ID = getattr(config, "ADMIN_ID", 0) or 0


def _today() -> str:
    return datetime.now(TZ).date().isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS usage ("
        "user_id INTEGER NOT NULL, day TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0, "
        "PRIMARY KEY (user_id, day))"
    )
    return conn


def used_today(user_id: int) -> int:
    try:
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT count FROM usage WHERE user_id = ? AND day = ?", (user_id, _today())
            ).fetchone()
        return row[0] if row else 0
    except sqlite3.Error as exc:
        logger.error("Limitni o'qib bo'lmadi: %s", exc)
        return 0  # baza xatosida foydalanuvchini to'smaymiz


def is_exhausted(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return False
    return used_today(user_id) >= DAILY_LIMIT


def record(user_id: int) -> None:
    """Muvaffaqiyatli yuborilgan yuklashni hisobga qo'shadi."""
    if user_id == ADMIN_ID:
        return
    try:
        with closing(_connect()) as conn:
            with conn:
                conn.execute(
                    "INSERT INTO usage (user_id, day, count) VALUES (?, ?, 1) "
                    "ON CONFLICT(user_id, day) DO UPDATE SET count = count + 1",
                    (user_id, _today()),
                )
                old = (datetime.now(TZ).date() - timedelta(days=7)).isoformat()
                conn.execute("DELETE FROM usage WHERE day < ?", (old,))
    except sqlite3.Error as exc:
        logger.error("Limitni yozib bo'lmadi: %s", exc)


def limit_markup():
    """Limit tugagan xabar tagidagi tugma (kanal havolasi bo'lsa)."""
    return promo.add_promo(None) if promo else None


def limit_text() -> str:
    text = (
        f"⛔ Bugungi bepul limit ({DAILY_LIMIT} ta yuklash) tugadi.\n"
        "Ertaga, soat 00:00 dan keyin yana yuklab olishingiz mumkin."
    )
    if promo and getattr(promo, "CHANNEL_LINK", ""):
        text += "\n\n📢 Yangiliklar va yangi imkoniyatlar — kanalimizda."
    return text


def status_text(user_id: int) -> str:
    if user_id == ADMIN_ID:
        return "👑 Siz adminsiz — sizda limit yo'q."
    used = used_today(user_id)
    left = max(DAILY_LIMIT - used, 0)
    return (
        f"📊 Bugun {used}/{DAILY_LIMIT} ta yuklash ishlatildi. Qoldi: {left} ta.\n"
        "Limit har kuni soat 00:00 da yangilanadi."
    )
