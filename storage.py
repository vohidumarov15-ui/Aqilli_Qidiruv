"""Foydalanuvchilar ro'yxati (users.json). Xavfsiz yozish: avval vaqtinchalik faylga."""
import json
import logging
import os
import shutil

from config import USERS_FILE

logger = logging.getLogger("topar_ai.storage")
_users: set[int] | None = None


def _load() -> set[int]:
    global _users
    if _users is None:
        _users = set()
        if USERS_FILE.exists():
            try:
                # utf-8-sig: PyCharm/Windows qo'shgan BOM belgisini ham o'qiydi
                text = USERS_FILE.read_text(encoding="utf-8-sig").strip()
                if text:  # bo'sh fayl xato emas
                    data = json.loads(text)
                    if isinstance(data, list):
                        _users = {int(x) for x in data}
            except Exception:
                logger.exception("users.json o'qib bo'lmadi — nusxasi users.bak ga saqlandi")
                try:
                    shutil.copy2(USERS_FILE, USERS_FILE.with_suffix(".bak"))
                except OSError:
                    pass
    return _users


def save_user(user_id: int) -> None:
    users = _load()
    if user_id in users:
        return
    users.add(user_id)
    logger.info("Yangi foydalanuvchi qo'shildi: %s (jami: %s)", user_id, len(users))
    try:
        tmp = USERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(users)), encoding="utf-8")
        os.replace(tmp, USERS_FILE)
    except Exception:
        logger.exception("users.json ga yozib bo'lmadi")


def users_count() -> int:
    return len(_load())