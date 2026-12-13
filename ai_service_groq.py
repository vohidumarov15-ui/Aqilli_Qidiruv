"""Groq bilan so'rovni tahlil qilish. Kalit yaroqsiz bo'lsa, oflayn rejimga o'tadi."""
import asyncio
import difflib
import json
import logging
import re

import openai
from openai import AsyncOpenAI
from pydantic import BaseModel

import config

logger = logging.getLogger("topar_ai.ai")


class SearchResult(BaseModel):
    answer_text: str
    search_keyword: str
    media_type: str = "audio"  # "audio", "video" yoki "link_only"


_client = (
    AsyncOpenAI(api_key=config.GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
    if config.GROQ_API_KEY
    else None
)
_enabled = _client is not None


def _is_auth_error(e: Exception) -> bool:
    return isinstance(e, (openai.AuthenticationError, openai.PermissionDeniedError))


def _disable(reason: str) -> None:
    global _enabled
    if _enabled:
        _enabled = False
        logger.error(
            "AI o'chirildi (%s). Bot oflayn rejimda ishlaydi. "
            ".env dagi GROQ_API_KEY ni tekshiring (console.groq.com/keys).",
            reason,
        )


async def check_gemini() -> None:
    """Bot ishga tushganda kalitni bir marta tekshiradi.
    Nomi o'zgarmagan (check_gemini), shunda bot.py ga tegish shart emas."""
    if not _enabled:
        logger.warning("GROQ_API_KEY topilmadi — oflayn rejim.")
        return
    try:
        await asyncio.wait_for(
            _client.chat.completions.create(
                model=config.GROQ_MODEL,
                messages=[{"role": "user", "content": "ok"}],
                max_tokens=300,
            ),
            timeout=20,
        )
        logger.info("AI ishlayapti (%s).", config.GROQ_MODEL)
    except Exception as e:
        if _is_auth_error(e):
            _disable(f"kalit yaroqsiz: {e}")
        else:
            logger.warning("AI tekshiruvi o'tmadi (vaqtincha bo'lishi mumkin): %s", e)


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
    "reels", "reel", "rels", "rells", "relis", "rils", "reelz", "reelslar",
    "relslar", "rellar", "stories", "story",
    "shorts", "tiktok", "instagram", "youtube",
    "kino", "kinolar", "film", "filmlar", "video", "videolar", "klip", "kliplar",
    "multik", "multiklar", "multfilm", "multfilim", "multfilmlar", "mult", "treyler",
    "musiqa", "qo'shiq", "qoshiq", "qo'shiqlar", "music", "song", "songs",
    "yangi", "eng", "zo'r", "yaxshi", "qiziq", "kulgili",
    "кино", "фильм", "видео", "клип", "мультик", "мультфильм", "музыка", "песня",
}


def is_generic_query(text: str) -> bool:
    words = re.findall(r"[\w']+", text.lower().replace("’", "'").replace("ʻ", "'"))
    if not words:
        return False
    for w in words:
        if w in GENERIC_WORDS:
            continue
        # imlo xatosi: umumiy so'zga juda o'xshash bo'lsa, umumiy deb hisoblaymiz
        if len(w) >= 4 and difflib.get_close_matches(w, GENERIC_WORDS, n=1, cutoff=0.75):
            continue
        return False
    return True


def _parse_json(text: str) -> SearchResult:
    """Model javobidan birinchi {...} blokni topib, JSON sifatida o'qiydi."""
    text = (text or "").strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"JSON topilmadi: {text[:100]}")
    return SearchResult.model_validate(json.loads(match.group(0)))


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

        Javobni faqat JSON ko'rinishida qaytar, boshqa hech narsa yozma:
        {{"answer_text": "...", "search_keyword": "...", "media_type": "audio|video|link_only"}}
        """
        try:
            resp = await asyncio.wait_for(
                _client.chat.completions.create(
                    model=config.GROQ_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                    max_tokens=800,
                    extra_body={"reasoning_effort": "low"},
                ),
                timeout=25,
            )
            result = _parse_json(resp.choices[0].message.content)
            return _normalize(result, user_text)
        except Exception as e:
            if _is_auth_error(e):
                _disable(f"kalit yaroqsiz: {e}")
            else:
                logger.warning("AI javob bermadi, oflayn rejim ishlatildi: %s", e)

    return _normalize(detect_intent_offline(user_text), user_text)