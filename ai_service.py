"""Gemini bilan so'rovni tahlil qilish. Kalit yaroqsiz bo'lsa, oflayn rejimga o'tadi."""
import asyncio
import logging
import re

from google import genai
from google.genai import errors
from pydantic import BaseModel

import config

logger = logging.getLogger("topar_ai.ai")


class SearchResult(BaseModel):
    answer_text: str
    search_keyword: str
    media_type: str = "audio"  # "audio", "video" yoki "link_only"


_client = genai.Client(api_key=config.GEMINI_API_KEY) if config.GEMINI_API_KEY else None
_enabled = _client is not None


def _is_auth_error(e: Exception) -> bool:
    if not isinstance(e, errors.APIError):
        return False
    code = getattr(e, "code", None)
    return code in (401, 403) or (code == 400 and "api key" in str(e).lower())


def _disable(reason: str) -> None:
    global _enabled
    if _enabled:
        _enabled = False
        logger.error(
            "Gemini o'chirildi (%s). Bot oflayn rejimda ishlaydi. "
            ".env dagi GEMINI_API_KEY ni tekshiring (aistudio.google.com/apikey).",
            reason,
        )


async def check_gemini() -> None:
    """Bot ishga tushganda kalitni bir marta tekshiradi."""
    if not _enabled:
        logger.warning("GEMINI_API_KEY topilmadi — oflayn rejim.")
        return
    try:
        await asyncio.wait_for(
            _client.aio.models.generate_content(model=config.GEMINI_MODEL, contents="ok"),
            timeout=20,
        )
        logger.info("Gemini ishlayapti (%s).", config.GEMINI_MODEL)
    except Exception as e:
        if _is_auth_error(e):
            _disable("kalit yaroqsiz")
        else:
            logger.warning("Gemini tekshiruvi o'tmadi (vaqtincha bo'lishi mumkin): %s", e)


def detect_intent_offline(query: str) -> SearchResult:
    q = query.strip()
    video_words = ["klip", "multik", "multfilm", "multfilim", "mult", "video",
                   "reels", "kino", "treyler"]
    is_video = any(w in q.lower() for w in video_words)
    return SearchResult(
        answer_text=f"«{q}» bo'yicha {'video ' if is_video else ''}qidirilmoqda...",
        search_keyword=q,
        media_type="video" if is_video else "audio",
    )


# Aniq nomi yo'q umumiy so'zlar: bunda bot o'zi tasodifiy video yuklamaydi,
# faqat Instagram/YouTube tugmalarini beradi.
GENERIC_WORDS = {
    "reels", "reel", "rels", "shorts", "tiktok", "instagram", "youtube",
    "kino", "kinolar", "film", "filmlar", "video", "videolar", "klip", "kliplar",
    "multik", "multiklar", "multfilm", "multfilim", "multfilmlar", "mult", "treyler",
    "musiqa", "qo'shiq", "qoshiq", "qo'shiqlar", "music", "song", "songs",
    "yangi", "eng", "zo'r", "yaxshi", "qiziq", "kulgili",
    "кино", "фильм", "видео", "клип", "мультик", "мультфильм", "музыка", "песня",
}


def is_generic_query(text: str) -> bool:
    words = re.findall(r"[\w']+", text.lower().replace("’", "'").replace("ʻ", "'"))
    return bool(words) and all(w in GENERIC_WORDS for w in words)


def _normalize(result: SearchResult, user_text: str) -> SearchResult:
    if is_generic_query(user_text):
        result.media_type = "link_only"
        result.search_keyword = user_text.strip()[:150]
        result.answer_text = (
            f"«{user_text.strip()[:60]}» — juda umumiy so'rov. "
            "Aniq nom yozing yoki quyidagi tugmalar orqali o'zingiz tanlang 👇"
        )
        return result
    if result.media_type not in ("audio", "video", "link_only"):
        result.media_type = "audio"
    result.search_keyword = (result.search_keyword or user_text).strip()[:150]
    text = (result.answer_text or f"«{user_text}» qidirilmoqda...").replace("*", "")
    result.answer_text = text.strip()[:500]
    return result


async def analyze(user_text: str) -> SearchResult:
    if _enabled:
        safe_text = user_text[:300].replace('"', "'")
        prompt = f"""
        Sen Topar AI aqlli qidiruv yordamchisisan.
        Foydalanuvchi quyidagini yozdi: "{safe_text}"

        Vazifang:
        1. 'answer_text' maydoniga o'zbek tilida qisqa, oddiy (yulduzchasiz) javob yoz.
        2. 'search_keyword' maydoniga YouTube'dan qidirish uchun eng aniq nomni yoz
           (imlo xatosi bo'lsa to'g'rila).
        3. 'media_type' maydoniga:
           - klip, multik, multfilm, video yoki treyler bo'lsa "video"
           - qo'shiq, musiqa, trek bo'lsa "audio"
           - umumiy savol yoki katta kino bo'lsa "link_only" yoz.
        """
        try:
            resp = await asyncio.wait_for(
                _client.aio.models.generate_content(
                    model=config.GEMINI_MODEL,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_schema": SearchResult,
                    },
                ),
                timeout=25,
            )
            result = resp.parsed
            if not isinstance(result, SearchResult):
                result = SearchResult.model_validate_json(resp.text)
            return _normalize(result, user_text)
        except Exception as e:
            if _is_auth_error(e):
                _disable(f"kalit yaroqsiz: {e}")
            else:
                logger.warning("Gemini javob bermadi, oflayn rejim ishlatildi: %s", e)

    return _normalize(detect_intent_offline(user_text), user_text)