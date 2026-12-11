"""yt-dlp orqali video/audio yuklash. Sinxron funksiyalar — asyncio.to_thread bilan chaqiriladi."""
import logging
import os
import shutil
import time
from dataclasses import dataclass

import yt_dlp
from yt_dlp.utils import DownloadCancelled, match_filter_func

import config

logger = logging.getLogger("topar_ai.downloader")

LIMIT_BYTES = config.MAX_FILE_MB * 1024 * 1024
# 49 MB dan katta formatlar tanlanmaydi (hajmi noma'lum bo'lsa o'tadi: "?" belgisi)
SIZE = f"[filesize<?{config.MAX_FILE_MB}M][filesize_approx<?{config.MAX_FILE_MB}M]"

HAS_FFMPEG = shutil.which("ffmpeg") is not None

# mp4/H.264 — Telegram va Telegram Desktop to'g'ri ko'rsatadi (webm/VP9 da oq ekran bo'lishi mumkin).
# Yangi YouTube ko'pincha video va audioni alohida beradi: ularni birlashtirish uchun ffmpeg kerak.
VIDEO_FORMATS: list[str | None] = [
    f"best[ext=mp4][vcodec^=?avc1][height<=?720]{SIZE}"
    f"/best[ext=mp4][height<=?720]{SIZE}"
    f"/best[height<=?720]{SIZE}",
]
if HAS_FFMPEG:
    VIDEO_FORMATS.append(
        f"bv*[height<=?720][ext=mp4]{SIZE}+ba[ext=m4a]{SIZE}"
        f"/bv*[height<=?720]{SIZE}+ba{SIZE}"
    )
VIDEO_FORMATS += [
    "18",  # YouTube'ning eski 360p mp4 (video+audio birga) formati
    f"best[height<=?480]{SIZE}/worst{SIZE}",
    None,  # yt-dlp standarti (oxirgi chora)
]
AUDIO_FORMATS = [
    f"bestaudio[ext=m4a]{SIZE}/bestaudio{SIZE}",
    f"worstaudio{SIZE}",
    "bestaudio/best",
]


@dataclass
class DownloadResult:
    path: str | None = None
    title: str = ""
    reason: str = "failed"  # failed | not_found | too_big | timeout


class _Collector:
    """yt-dlp xabarlarini ushlaydi: konsolni to'ldirmaydi, 'fayl katta' holatini aniqlaydi."""

    def __init__(self) -> None:
        self.too_big = False

    def _scan(self, msg: str) -> None:
        if "larger than max-filesize" in str(msg):
            self.too_big = True

    def debug(self, msg: str) -> None:
        self._scan(msg)

    def info(self, msg: str) -> None:
        self._scan(msg)

    def warning(self, msg: str) -> None:
        self._scan(msg)

    def error(self, msg: str) -> None:
        self._scan(msg)
        logger.warning("yt-dlp: %s", msg)


class AbortDownload(DownloadCancelled):
    """Yuklashni o'zimiz to'xtatamiz (vaqt tugadi yoki fayl juda katta)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
        "max_filesize": LIMIT_BYTES,
        "merge_output_format": "mp4",
    }
    if config.COOKIES_FILE and os.path.isfile(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    if config.PROXY_URL:
        opts["proxy"] = config.PROXY_URL
    return opts


def _clean(out_dir: str) -> None:
    for name in os.listdir(out_dir):
        full = os.path.join(out_dir, name)
        try:
            if os.path.isfile(full):
                os.remove(full)
            else:
                shutil.rmtree(full, ignore_errors=True)
        except OSError:
            pass


def _find_file(ydl, entry: dict, out_dir: str) -> str | None:
    for r in entry.get("requested_downloads") or []:
        fp = r.get("filepath") or r.get("_filename")
        if fp and os.path.isfile(fp):
            return fp
    try:
        fp = ydl.prepare_filename(entry)
        if fp and os.path.isfile(fp):
            return fp
    except Exception:
        pass
    files = [
        os.path.join(out_dir, f)
        for f in os.listdir(out_dir)
        if not f.endswith((".part", ".ytdl", ".temp"))
        and os.path.isfile(os.path.join(out_dir, f))
    ]
    return max(files, key=os.path.getsize) if files else None


def _search(query: str, limit: int = 5) -> list[str] | None:
    """YouTube'da qidiradi. Xato bo'lsa None, topilmasa bo'sh ro'yxat qaytaradi."""
    opts = _base_opts()
    opts.update({"extract_flat": True, "skip_download": True, "socket_timeout": 20})
    opts.pop("max_filesize", None)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    except Exception as e:
        logger.warning("Qidiruv xatosi: %s", e)
        return None

    max_sec = config.MAX_MINUTES_SEARCH * 60
    urls: list[str] = []
    for e in (info or {}).get("entries") or []:
        if not e:
            continue
        url = e.get("url") or ""
        if not url and e.get("id"):
            url = f"https://www.youtube.com/watch?v={e['id']}"
        if "youtube.com/watch" not in url and "youtu.be/" not in url:
            continue  # kanal yoki pleylist natijalarini o'tkazib yuboramiz
        duration = e.get("duration")
        if duration and duration > max_sec:
            continue  # film va uzun efirlar
        urls.append(url)
    return urls


def _download_one(
    url: str, out_dir: str, is_video: bool, started: float, max_minutes: int
) -> DownloadResult:
    formats = VIDEO_FORMATS if is_video else AUDIO_FORMATS
    duration_filter = match_filter_func(f"duration <? {max_minutes * 60}")
    last_title = url

    def hook(d: dict) -> None:
        if time.monotonic() - started > config.DOWNLOAD_TIMEOUT_SEC:
            raise AbortDownload("timeout")
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total > LIMIT_BYTES * 1.05 or done > LIMIT_BYTES * 1.05:
                raise AbortDownload("too_big")

    reason = "failed"
    for fmt in formats:
        _clean(out_dir)
        opts = _base_opts()
        opts["outtmpl"] = os.path.join(out_dir, "%(title).50s.%(ext)s")
        opts["match_filter"] = duration_filter
        opts["progress_hooks"] = [hook]
        collector = _Collector()
        opts["logger"] = collector
        if fmt:
            opts["format"] = fmt
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not info:
                    continue
                entry = info["entries"][0] if info.get("entries") else info
                if not entry:
                    continue
                last_title = entry.get("title") or last_title
                path = _find_file(ydl, entry, out_dir)
                if path:
                    return DownloadResult(path=path, title=last_title, reason="ok")
                if collector.too_big:
                    reason = "too_big"
        except AbortDownload as e:
            reason = e.reason
            if e.reason == "timeout":
                break
        except Exception as e:
            logger.warning("yt-dlp xatosi (format=%s): %s", fmt, e)
    return DownloadResult(path=None, title=last_title, reason=reason)


def download_media(
    query_or_url: str, out_dir: str, is_video: bool, is_direct_url: bool
) -> DownloadResult:
    started = time.monotonic()

    if is_direct_url:
        return _download_one(query_or_url, out_dir, is_video, started, config.MAX_MINUTES_LINK)

    urls = _search(query_or_url)
    if urls is None:
        return DownloadResult(title=query_or_url, reason="failed")
    if not urls:
        return DownloadResult(title=query_or_url, reason="not_found")

    last = DownloadResult(title=query_or_url, reason="failed")
    for url in urls[:3]:  # birinchisi bo'lmasa, keyingi natijani sinaymiz
        res = _download_one(url, out_dir, is_video, started, config.MAX_MINUTES_SEARCH)
        if res.path:
            return res
        last = res
        if res.reason == "timeout":
            break
    return last