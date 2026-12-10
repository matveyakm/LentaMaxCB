#!/usr/bin/env python3
"""
Инспектор чеков из mail/ (.eml и .mbox, включая вложенные папки Takeout).

Показывает отправителей/темы/форматы, находит чеки Ленты (ОФД «Такском»)
и сохраняет образец в mail/_sample.html и mail/_sample.txt — по нему
пишется парсер позиций.

Запуск:
    ./.venv/bin/python parse_receipts.py
"""
from __future__ import annotations

import json
import mailbox
from collections import Counter
from email import policy
from email.message import Message
from email.parser import BytesParser
from pathlib import Path

from config import MAIL


def iter_messages():
    """Все сообщения из mail/**/*.eml и mail/**/*.mbox, с дедупом по Message-ID."""
    if not MAIL.exists():
        return
    seen: set[str] = set()
    for p in sorted(MAIL.rglob("*.eml")):
        msg = BytesParser(policy=policy.default).parsebytes(p.read_bytes())
        mid = (msg.get("Message-ID") or f"file:{p}").strip()
        if mid in seen:
            continue
        seen.add(mid)
        yield str(p.relative_to(MAIL)), msg
    for p in sorted(MAIL.rglob("*.mbox")):
        box = mailbox.mbox(str(p))
        for i, msg in enumerate(box):
            mid = (msg.get("Message-ID") or f"{p}#{i}").strip()
            if mid in seen:
                continue
            seen.add(mid)
            yield f"{p.relative_to(MAIL)}#{i}", msg


def is_lenta(msg: Message) -> bool:
    frm = str(msg.get("From") or "").lower()
    subj = str(msg.get("Subject") or "").lower()
    return ("taxcom" in frm or "такс" in frm) and ("лента" in subj)


def html_body(msg: Message) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            try:
                return part.get_content()
            except Exception:
                pass
    return ""


def text_body(msg: Message) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            try:
                return part.get_content()
            except Exception:
                pass
    return ""


def parts_of(msg: Message) -> list[dict]:
    out = []
    for part in msg.walk():
        out.append(
            {
                "type": part.get_content_type(),
                "disposition": part.get_content_disposition(),
                "filename": part.get_filename(),
            }
        )
    return out


def main() -> None:
    senders: Counter[str] = Counter()
    subjects: Counter[str] = Counter()
    ctypes: Counter[str] = Counter()
    rows: list[dict] = []
    lenta_rows: list[tuple[str, Message]] = []

    for name, msg in iter_messages():
        frm = str(msg.get("From") or "")
        subj = str(msg.get("Subject") or "")
        date = str(msg.get("Date") or "")
        pl = parts_of(msg)
        for p in pl:
            ctypes[p["type"]] += 1
        senders[frm] += 1
        subjects[subj] += 1
        rows.append({"file": name, "from": frm, "subject": subj, "date": date, "parts": pl})
        if is_lenta(msg):
            lenta_rows.append((name, msg))

    print(f"Писем: {len(rows)} | чеков Ленты: {len(lenta_rows)}")
    if not rows:
        print(f"Пусто. Положи .eml/.mbox в {MAIL} или запусти gmail_fetch.py.")
        return

    print("\n=== Отправители ===")
    for s, n in senders.most_common(15):
        print(f"  {n:5}  {s}")

    print("\n=== Типы частей ===")
    for t, n in ctypes.most_common(15):
        print(f"  {n:5}  {t}")

    print("\n=== Примеры тем ===")
    for s, n in subjects.most_common(10):
        print(f"  {n:5}  {s[:90]}")

    (MAIL / "_summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nСводка → {MAIL / '_summary.json'}")

    if lenta_rows:
        name, msg = lenta_rows[0]
        html = html_body(msg)
        text = text_body(msg)
        if html:
            (MAIL / "_sample.html").write_text(html, encoding="utf-8")
        if text:
            (MAIL / "_sample.txt").write_text(text, encoding="utf-8")
        print(f"Образец чека ({name}):")
        print(f"  HTML → {MAIL / '_sample.html'} ({len(html)} симв.)")
        print(f"  текст → {MAIL / '_sample.txt'} ({len(text)} симв.)")
        dates = [str(m.get("Date") or "") for _, m in lenta_rows]
        print(f"  диапазон дат писем: первый {dates[-1][:31]} … последний {dates[0][:31]}")
    else:
        print("Чеки Ленты не найдены. Проверь отправителя/тему в _summary.json.")


if __name__ == "__main__":
    main()
