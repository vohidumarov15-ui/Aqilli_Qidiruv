"""Topar AI — ishga tushirish fayli. Ishga tushirish: python bot.py"""
import asyncio
import logging
import shutil

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import ErrorEvent

import ai_service_groq
import config
from handlers import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("topar_ai")

dp = Dispatcher()
dp.include_router(router)


@dp.errors()
async def on_error(event: ErrorEvent) -> bool:
    """Kutilmagan xatolar botni to'xtatmaydi, faqat logga yoziladi."""
    logger.error("Xabarni qayta ishlashda xato: %s", event.exception, exc_info=event.exception)
    return True


def check_environment() -> None:
    """YouTube yuklash uchun kerakli dasturlar yo'qligini oldindan ogohlantiradi."""
    if not shutil.which("deno"):
        logger.warning(
            "Deno topilmadi — YouTube formatlari chiqmasligi mumkin. "
            "O'rnating: winget install DenoLand.Deno (keyin PyCharm'ni qayta oching)"
        )
    if not shutil.which("ffmpeg"):
        logger.warning(
            "ffmpeg topilmadi — video/audio birlashtirib bo'lmaydi, YouTube'da sifat cheklanadi. "
            "O'rnating: winget install Gyan.FFmpeg (keyin PyCharm'ni qayta oching)"
        )


async def main() -> None:
    if not config.BOT_TOKEN:
        raise SystemExit(".env faylida BOT_TOKEN topilmadi!")

    session_kwargs = {"timeout": 300}  # katta fayl yuborish uchun
    if config.PROXY_URL:
        session_kwargs["proxy"] = config.PROXY_URL
    bot = Bot(token=config.BOT_TOKEN, session=AiohttpSession(**session_kwargs))

    try:
        check_environment()
        await ai_service_groq.check_gemini()
        print("Topar AI boti ishga tushdi!")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())