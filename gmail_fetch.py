#!/usr/bin/env python3
"""
Скачивает письма-чеки Ленты из Gmail по IMAP в mail/*.eml.

Нужен «пароль приложения» Google (не обычный пароль):
  Google Account → Безопасность → Двухэтапная аутентификация → Пароли приложений
Также должен быть включён IMAP: Gmail → Настройки → Пересылка и POP/IMAP → Включить IMAP.

Запуск (пароль не попадёт в историю, если передать через getpass):
  ./.venv/bin/python gmail_fetch.py

Или через переменные окружения:
  GMAIL_USER=you@gmail.com GMAIL_APP_PASSWORD=xxxx ./.venv/bin/python gmail_fetch.py

Поиск писем настраивается: GMAIL_QUERY='from:(lenta) OR subject:(чек)'
"""
from __future__ import annotations

import hashlib
import imaplib
import os
from email import policy
from email.parser import BytesParser
from getpass import getpass
from pathlib import Path

IMAP_HOST = "imap.gmail.com"
from config import MAIL as OUT

# Все чеки Ленты приходят от ОФД «Такском» (адрес в домене taxcom).
# Кириллицу в IMAP-запросе не используем — фильтр по теме делаем уже при разборе.
QUERY = os.environ.get("GMAIL_QUERY", "from:(taxcom)")


def select_mailbox(m: imaplib.IMAP4_SSL) -> str:
    for box in ('"[Gmail]/All Mail"', "INBOX"):
        typ, _ = m.select(box, readonly=True)
        if typ == "OK":
            return box
    raise SystemExit("Не удалось открыть почтовый ящик (All Mail / INBOX).")


def safe_name(msg, uid: bytes) -> str:
    mid = (msg.get("Message-ID") or "").strip()
    if mid:
        return hashlib.sha1(mid.encode("utf-8", "ignore")).hexdigest()[:16] + ".eml"
    return f"uid{uid.decode()}.eml"


def main() -> None:
    user = os.environ.get("GMAIL_USER") or input("Gmail: ").strip()
    pwd = os.environ.get("GMAIL_APP_PASSWORD") or getpass("App password: ")

    try:
        m = imaplib.IMAP4_SSL(IMAP_HOST)
        m.login(user, pwd)
    except imaplib.IMAP4.error as e:
        raise SystemExit(
            f"Не удалось войти в Gmail: {e}. Проверь пароль приложения и включённый IMAP."
        )
    box = select_mailbox(m)
    print(f"Ящик: {box}")

    uids: list[bytes] = []
    for q in (QUERY, "from:(ofd)", "subject:(receipt)"):
        quoted = '"' + q.replace('"', '\\"') + '"'
        typ, data = m.uid("search", None, "X-GM-RAW", quoted)
        uids = data[0].split() if data and data[0] else []
        print(f"Запрос {q!r}: {len(uids)} писем")
        if uids:
            break

    saved = skipped = 0
    for i, uid in enumerate(uids, 1):
        typ, msgdata = m.uid("fetch", uid, "(BODY.PEEK[])")
        raw = b"".join(part[1] for part in msgdata if isinstance(part, tuple))
        if not raw:
            continue
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        path = OUT / safe_name(msg, uid)
        if path.exists():
            skipped += 1
            continue
        path.write_bytes(raw)
        saved += 1
        if i % 25 == 0:
            print(f"  {i}/{len(uids)}  (сохранено {saved})")

    m.logout()
    print(f"\nГотово: сохранено {saved}, уже было {skipped} → {OUT}")


if __name__ == "__main__":
    main()
