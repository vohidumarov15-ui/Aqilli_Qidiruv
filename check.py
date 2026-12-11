"""Diagnostika: python check.py — nima ishlamayotganini bir zumda ko'rsatadi."""
import json
import os
import shutil
import urllib.request

import config


def ok(msg): print(f"[OK]    {msg}")
def bad(msg): print(f"[XATO]  {msg}")


# 1. Telegram
if not config.BOT_TOKEN:
    bad(".env da BOT_TOKEN yo'q")
else:
    try:
        url = f"https://api.telegram.org/bot{config.BOT_TOKEN}/getMe"
        data = json.load(urllib.request.urlopen(url, timeout=15))
        ok(f"Telegram ulandi: @{data['result']['username']}")
    except Exception as e:
        bad(f"Telegram'ga ulanib bo'lmadi (internet/VPN?): {type(e).__name__}")

# 2. ADMIN_ID
ok(f"ADMIN_ID o'rnatilgan") if config.ADMIN_ID else bad("ADMIN_ID yo'q — /stats ishlamaydi")

# 3. Gemini
if not config.GEMINI_API_KEY:
    bad("GEMINI_API_KEY yo'q (bot oflayn rejimda ishlaydi)")
else:
    try:
        from google import genai
        c = genai.Client(api_key=config.GEMINI_API_KEY)
        c.models.generate_content(model=config.GEMINI_MODEL, contents="ok")
        ok(f"Gemini kaliti ishlaydi ({config.GEMINI_MODEL})")
    except Exception as e:
        bad(f"Gemini: {str(e)[:160]}")

# 4. yt-dlp, Deno, ffmpeg
try:
    import yt_dlp
    ok(f"yt-dlp versiyasi: {yt_dlp.version.__version__}")
except Exception as e:
    bad(f"yt-dlp topilmadi: {e}")
ok("Deno topildi") if shutil.which("deno") else bad("Deno yo'q (YouTube uchun kerak: winget install DenoLand.Deno)")
ok("ffmpeg topildi") if shutil.which("ffmpeg") else print("[INFO]  ffmpeg yo'q (majburiy emas)")

# 5. YouTube formatlari
try:
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as y:
        info = y.extract_info("https://www.youtube.com/watch?v=jNQXAC9IWRw", download=False)
    n = len(info.get("formats") or [])
    ok(f"YouTube formatlari: {n} ta") if n else bad("YouTube formatlari bo'sh")
except Exception as e:
    bad(f"YouTube: {str(e)[:160]}")

# 6. Instagram cookies
ok("cookies.txt topildi") if os.path.isfile(config.COOKIES_FILE) else print("[INFO]  cookies.txt yo'q (Instagram login so'rasa kerak bo'ladi)")