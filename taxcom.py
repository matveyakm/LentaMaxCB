#!/usr/bin/env python3
"""
Парсер HTML-чеков ОФД «Такском» (письма «Кассовый чек от ООО "Лента"»).

Чек — это вложенные таблицы, но текст в DOM идёт в читаемом порядке:
    ПРИХОД
    <название, возможно в несколько строк>
    ;
    шт.
    [М+]
    1
    x
    159.99
    159.99
    НДС 22%
    ...
    ИТОГО:
    159.99

parse_receipt(html, subject) -> dict с позициями и реквизитами.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

NUM_RE = re.compile(r"^\d+(?:[.,]\d+)?$")
MARKERS = {";", "шт.", "шт", "[М+]", "[М]", "кг", "г", "л", "мл", "м2", "м3"}


def to_num(s: str) -> float:
    return float(s.replace("\u00a0", "").replace(" ", "").replace(",", "."))


def is_num(s: str) -> bool:
    return bool(NUM_RE.match((s or "").strip()))


def clean_name(parts: list[str]) -> str:
    out = []
    for p in parts:
        p = p.strip()
        if not p or p in MARKERS:
            continue
        out.append(p)
    name = re.sub(r"\s+", " ", " ".join(out)).strip()
    return re.sub(r"\s*;\s*$", "", name)


def parse_items(lines: list[str]) -> list[dict]:
    items: list[dict] = []
    buf: list[str] = []
    op = "ПРИХОД"
    i, n = 0, len(lines)
    while i < n:
        l = lines[i]
        up = l.upper()

        if up in ("ПРИХОД", "ВОЗВРАТ"):
            op = up
            buf = []
            i += 1
            continue
        if up.startswith("ИТОГО"):
            break

        # блок позиции: <qty> x <price> <sum>
        if (
            i + 3 < n
            and lines[i + 1].lower() == "x"
            and is_num(l)
            and is_num(lines[i + 2])
            and is_num(lines[i + 3])
        ):
            qty = to_num(l)
            price = to_num(lines[i + 2])
            total = to_num(lines[i + 3])
            items.append(
                {
                    "name": clean_name(buf),
                    "qty": qty,
                    "price": price,
                    "total": total if op == "ПРИХОД" else -total,
                    "op": op,
                }
            )
            buf = []
            i += 4
            continue

        # служебные строки после позиции — режут накопленное имя
        if l in ("Признак предмета расчета", "Признак способа расчета"):
            i += 2  # пропускаем и значение следующей строкой
            buf = []
            continue

        buf.append(l)
        i += 1
    return items


def parse_receipt(html: str, subject: str = "") -> dict:
    soup = BeautifulSoup(html or "", "lxml")
    lines = [l.strip() for l in soup.get_text("\n").split("\n")]
    lines = [l for l in lines if l]

    items = parse_items(lines)

    total = None
    for idx, l in enumerate(lines):
        up = l.upper()
        if up.startswith("ИТОГО") and idx + 1 < len(lines) and is_num(lines[idx + 1]):
            total = to_num(lines[idx + 1])
            break

    date = None
    m = re.search(r"(\d{2}\.\d{2}\.\d{4})", subject or "")
    if m:
        date = m.group(1)
    if not date:
        m = re.search(r"(\d{2}\.\d{2}\.\d{2,4})\s+\d{2}:\d{2}", "\n".join(lines[:40]))
        if m:
            date = m.group(1)

    time = None
    m = re.search(r"\b(\d{2}:\d{2})\b", "\n".join(lines[:40]))
    if m:
        time = m.group(1)

    address = store = receipt_no = None
    for idx, l in enumerate(lines):
        if l.startswith("ИНН"):
            if idx + 1 < len(lines):
                address = lines[idx + 1]
            if idx + 2 < len(lines):
                store = lines[idx + 2]
            break
    m = re.search(r"ЧЕК\s*№:?\s*(\d+)", "\n".join(lines))
    if m:
        receipt_no = m.group(1)

    return {
        "date": date,
        "time": time,
        "address": address,
        "store": store,
        "receipt_no": receipt_no,
        "total": total,
        "items": items,
        "subject": subject,
    }
