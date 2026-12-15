"""Telegram buyruqlari va xabarlarni qayta ishlash."""
import asyncio
import logging
import os
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot, Router, types
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import FSInputFile, ReactionTypeEmoji

import ai_service_groq
import config
import keyboards
import limits
import promo
from downloader import DownloadResult, download_media
from storage import save_user, users_count

logger = logging.getLogger("topar_ai.handlers")
router = Router()

URL_RE = re.compile(r"https?://\S+")
DOWNLOAD_SEM = asyncio.Semaphore(config.MAX_PARALLEL_DOWNLOADS)
ACTIVE_USERS: set[int] = set()  # bitta odam bir vaqtda bitta yuklash

ERROR_TEXTS = {
    "not_found": "😔 Hech narsa topilmadi. Nomini boshqacha yozib ko'ring.",
    "too_big": f"😔 Fayl juda katta. Telegram orqali {config.MAX_FILE_MB} MB gacha yuboriladi.",
    "timeout": "⏱ Yuklash juda uzoq cho'zildi (internet sekin yoki fayl katta). "
               "Qisqaroq video tanlang.",
    "failed": "😔 Yuklab bo'lmadi. Havola ochiq va to'g'ri ekanini tekshiring "
              "yoki boshqa nom yozing.",
}


# ---------- yordamchilar ----------
async def _keep_action(bot: Bot, chat_id: int, action: str, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await bot.send_chat_action(chat_id, action)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=4)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def chat_action(bot: Bot, chat_id: int, action: str):
    """Chat tepasida 'video yuborilmoqda...' holatini ko'rsatadi (alohida xabarsiz)."""
    stop = asyncio.Event()
    task = asyncio.create_task(_keep_action(bot, chat_id, action, stop))
    try:
        yield
    finally:
        stop.set()
        await task


async def react(message: types.Message, emoji: str = "👀") -> None:
    try:
        await message.bot.set_message_reaction(
            chat_id=message.chat.id,
            message_id=message.message_id,
            reaction=[ReactionTypeEmoji(emoji=emoji)],
        )
    except Exception:
        pass


async def _retry(factory, attempts: int = 3):
    """Tarmoq uzilishlarida yuborishni qayta urinadi."""
    for i in range(attempts):
        try:
            return await factory()
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramNetworkError:
            if i == attempts - 1:
                raise
            await asyncio.sleep(2 * (i + 1))
    return None


async def _send_file(message: types.Message, res: DownloadResult, is_video: bool) -> None:
    media = FSInputFile(res.path)
    ext = Path(res.path).suffix.lower()
    title = res.title or "Topar AI"

    async def as_document():
        return await message.answer_document(
            document=media, caption=f"{'🎬' if is_video else '🎶'} {title}"[:1000], reply_markup=promo.add_promo()
        )

    try:
        if is_video and ext == ".mp4":
            await _retry(lambda: message.answer_video(
                video=media, caption=f"🎬 {title}"[:1000], supports_streaming=True, reply_markup=promo.add_promo()))
        elif not is_video and ext in (".mp3", ".m4a"):
            await _retry(lambda: message.answer_audio(
                audio=media, title=title[:64], caption=f"🎶 {title}\n🤖 Topar AI"[:1000], reply_markup=promo.add_promo()))
        else:
            await _retry(as_document)  # Telegram o'ynata olmaydigan format — fayl sifatida
    except TelegramBadRequest:
        logger.exception("Telegram formatni qabul qilmadi, fayl sifatida yuborilmoqda")
        await _retry(as_document)


async def fetch_and_send(
    message: types.Message, query: str, is_video: bool, is_direct_url: bool
) -> None:
    if limits.is_exhausted(message.from_user.id):
        await message.answer(limits.limit_text(), reply_markup=limits.limit_markup())
        return
    action = "upload_video" if is_video else "upload_voice"
    with tempfile.TemporaryDirectory() as tmp_dir:
        async with chat_action(message.bot, message.chat.id, action):
            try:
                async with DOWNLOAD_SEM:
                    res = await asyncio.to_thread(
                        download_media, query, tmp_dir, is_video, is_direct_url
                    )
            except Exception:
                logger.exception("Yuklashda kutilmagan xato")
                res = DownloadResult(title=query, reason="failed")

            if not res.path or not os.path.exists(res.path):
                await message.answer(ERROR_TEXTS.get(res.reason, ERROR_TEXTS["failed"]))
                return

            if os.path.getsize(res.path) > config.MAX_FILE_MB * 1024 * 1024:
                await message.answer(ERROR_TEXTS["too_big"])
                return

            try:
                await _send_file(message, res, is_video)
                limits.record(message.from_user.id)
            except Exception:
                logger.exception("Faylni Telegram'ga yuborib bo'lmadi")
                await message.answer("😔 Faylni yuborishda xatolik yuz berdi. Qayta urinib ko'ring.")


# ---------- buyruqlar ----------
START_TEXT = (
    "Assalomu alaykum! 👋\n"
    "Men Topar AI — qo‘shiq, klip, multfilm yoki istalgan havoladagi videoni "
    "topib va yuklab beruvchi botman.\n\n"
    "📌 Nima qilishim mumkin:\n"
    "• Qo‘shiq nomini yozing — audio tashlab beraman\n"
    "• Klip yoki multik nomini yozing — video qilib yuklab beraman\n"
    "• YouTube / Instagram havola tashlang — skachat qilib beraman!"
)


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: types.Message):
    if message.from_user:
        save_user(message.from_user.id)
    await message.answer(START_TEXT, reply_markup=promo.add_promo(keyboards.start_kb()))


@router.message(Command("order"))
async def cmd_order(message: types.Message):
    if message.from_user:
        save_user(message.from_user.id)
    await message.answer(
        "💼 Bloggerlar va biznes egalari uchun!\n\n"
        "Mijozlaringiz va obunachilaringizga kontentni 1 soniyada topib beradigan "
        "shaxsiy AI bot yasab beramiz.\n\n"
        "👇 Buyurtma uchun bog'laning:",
        reply_markup=keyboards.order_kb(),
    )


@router.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.from_user:
        save_user(message.from_user.id)
    if config.ADMIN_ID and message.from_user and message.from_user.id == config.ADMIN_ID:
        await message.answer(
            f"📊 Botingizdan foydalangan odamlar soni: <b>{users_count()}</b> nafar",
            parse_mode="HTML",
        )


@router.message(Command("limit"))
async def cmd_limit(message: types.Message):
    if message.from_user:
        await message.answer(limits.status_text(message.from_user.id))


# ---------- asosiy qidiruv ----------
@router.message()
async def handle_search(message: types.Message):
    if not message.text or not message.from_user:
        return

    save_user(message.from_user.id)
    user_text = message.text.strip()
    if not user_text or user_text.startswith("/"):
        return  # noma'lum buyruqlar qidiruvga ketmaydi

    uid = message.from_user.id
    if uid in ACTIVE_USERS:
        await message.answer("⏳ Avvalgi so'rovingiz hali bajarilmoqda. Tugashini kuting.")
        return

    ACTIVE_USERS.add(uid)
    try:
        url_match = URL_RE.search(user_text)
        if url_match:
            await react(message)  # qabul qilinganini darhol ko'rsatadi
            await fetch_and_send(message, url_match.group(0), True, True)
            return

        wait_msg = await message.answer("🔍 Qidiryapman...")
        result = await ai_service_groq.analyze(user_text)
        markup = promo.add_promo(keyboards.links_kb(result.search_keyword))
        try:
            await wait_msg.edit_text(text=result.answer_text, reply_markup=markup)
        except Exception:
            logger.warning("Xabarni tahrirlab bo'lmadi, yangisi yuborildi")
            await message.answer(result.answer_text, reply_markup=markup)

        if result.media_type in ("audio", "video"):
            await fetch_and_send(
                message, result.search_keyword, result.media_type == "video", False
            )
    finally:
        ACTIVE_USERS.discard(uid)