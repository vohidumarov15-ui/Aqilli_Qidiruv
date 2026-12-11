"""Inline tugmalar."""
import urllib.parse

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config


def _admin_button(text: str) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=text, url=f"https://t.me/{config.ADMIN_USERNAME}")]


def start_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[_admin_button("🤖 O'z sahifam uchun shunday bot")]
    )


def order_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[_admin_button("🤖 Buyurtma berish")])


def links_kb(keyword: str) -> InlineKeyboardMarkup:
    clean_tag = "".join(ch for ch in keyword.lower() if ch.isalnum())
    encoded = urllib.parse.quote(keyword)
    insta = f"https://www.instagram.com/explore/tags/{clean_tag or 'reels'}/"
    youtube = f"https://www.youtube.com/results?search_query={encoded}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📸 Instagram'dan topish", url=insta)],
            [InlineKeyboardButton(text="▶️ YouTube'dan ko'rish", url=youtube)],
            _admin_button("🤖 O'z sahifam uchun shunday bot"),
        ]
    )