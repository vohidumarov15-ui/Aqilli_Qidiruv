"""Barcha sozlamalar shu yerda. Maxfiy qiymatlar .env faylidan olinadi."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(dotenv_path=BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def _str(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


# --- Maxfiy kalitlar (.env) ---
BOT_TOKEN = _str("BOT_TOKEN")
# GEMINI_API_KEY = _str("GEMINI_API_KEY")
# GEMINI_MODEL = _str("GEMINI_MODEL", "gemini-3.8-flash")
GROQ_API_KEY = _str("GROQ_API_KEY")
GROQ_MODEL = _str("GROQ_MODEL", "openai/gpt-oss-20b")

# --- Admin ---
ADMIN_ID = _int("ADMIN_ID", 0)  # raqamli Telegram ID (@userinfobot dan bilib oling)
ADMIN_USERNAME = _str("ADMIN_USERNAME", "umaroff_v")

# --- Yuklash cheklovlari ---
MAX_FILE_MB = 49  # Telegram bot orqali yuborish chegarasi ~50 MB
MAX_PARALLEL_DOWNLOADS = 3
DOWNLOAD_TIMEOUT_SEC = 300  # bitta so'rov uchun umumiy vaqt
MAX_MINUTES_SEARCH = 15  # nom bo'yicha qidirilganda eng uzun video
MAX_MINUTES_LINK = 30  # havola bo'yicha eng uzun video

# --- Ixtiyoriy ---
# Instagram ba'zan login talab qiladi: brauzerdan cookies.txt eksport qilib shu yerga qo'ying
COOKIES_FILE = _str("COOKIES_FILE", str(BASE_DIR / "cookies.txt"))
# VPN/proxy kerak bo'lsa, masalan: http://127.0.0.1:7890
PROXY_URL = _str("PROXY_URL")

USERS_FILE = BASE_DIR / "users.json"