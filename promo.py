"""Kanal tugmasi (ixtiyoriy). Havola .env dagi CHANNEL_LINK dan olinadi; bo'sh bo'lsa, hech narsa ko'rinmaydi."""
import os

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from dotenv import load_dotenv

load_dotenv()

CHANNEL_LINK = (os.getenv("CHANNEL_LINK") or "").strip()
BUTTON_TEXT = (os.getenv("CHANNEL_BUTTON_TEXT") or "📢 Kanalimizga o'tish").strip()


def add_promo(markup=None):
    """Inline klaviaturaning pastiga kanal tugmasini qo'shadi. Havola yo'q bo'lsa, o'zgarishsiz qaytaradi."""
    if not CHANNEL_LINK:
        return markup
    button = InlineKeyboardButton(text=BUTTON_TEXT, url=CHANNEL_LINK)
    if markup is None:
        return InlineKeyboardMarkup(inline_keyboard=[[button]])
    if isinstance(markup, InlineKeyboardMarkup):
        return InlineKeyboardMarkup(inline_keyboard=[*markup.inline_keyboard, [button]])
    return markup  # oddiy (pastki) klaviaturaga tegmaymiz
