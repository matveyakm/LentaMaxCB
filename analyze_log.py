#!/usr/bin/env python3
"""
Сводка по сетевому логу recon/logs/*.jsonl — ищем API Ленты.

Группирует запросы по эндпоинтам, помечает те, что похожи на нужные
(кешбэк, категории, офферы, история покупок, авторизация), и показывает
превью JSON-ответа. Запускается локально.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
LOGS = BASE / "recon" / "logs"

# Ключевые слова, по которым узнаём «наши» эндпоинты.
KEYS = (
    "cashback", "bonus", "categor", "offer", "promo", "loyalty",
    "transaction", "purchase", "receipt", "order", "history",
    "profile", "auth", "login", "user", "card", "wallet", "balance",
)


def norm_path(url: str) -> str:
    p = urlparse(url)
    path = re.sub(r"/\d+(?=/|$)", "/{id}", p.path)
    path = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{8,}", "{uuid}", path)
    return f"{p.netloc}{path}"


def load() -> list[dict]:
    rows: list[dict] = []
    for f in sorted(LOGS.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def preview(body: str, limit: int = 1200) -> str:
    try:
        body = json.dumps(json.loads(body), ensure_ascii=False, indent=2)
    except Exception:
        pass
    out = body[:limit]
    return "  " + out.replace("\n", "\n  ")


def main() -> None:
    rows = load()
    if not rows:
        print(f"Нет логов в {LOGS}. Сначала запусти:  ./.venv/bin/python recon.py")
        return

    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[norm_path(r["url"])].append(r)

    print(f"Всего записей: {len(rows)}, уникальных эндпоинтов: {len(groups)}\n")

    candidates = []
    for key, items in groups.items():
        r = items[0]
        ct = (r.get("content_type") or "").lower()
        is_api = r["resource_type"] in ("xhr", "fetch") or "json" in ct
        if is_api:
            hit = any(k in key.lower() for k in KEYS)
            candidates.append((hit, key, items))

    if not candidates:
        print("API-подобных запросов не нашлось. Убедись, что открывал нужные разделы.")
        return

    print("=== Кандидаты в API (<<< = похоже на нужное) ===\n")
    for hit, key, items in sorted(candidates, key=lambda t: (not t[0], -len(t[2]))):
        r = items[0]
        mark = "   <<< похоже на нужное" if hit else ""
        print(f"[{r['method']}] {key}   (x{len(items)}, status {r['status']}){mark}")
        if r.get("body"):
            print(preview(r["body"]))
        print()

    total_hits = sum(1 for hit, _, _ in candidates if hit)
    print(f"Итого: {len(candidates)} эндпоинтов, из них подозрительных (по ключевым словам): {total_hits}")


if __name__ == "__main__":
    main()
