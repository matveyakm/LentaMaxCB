#!/usr/bin/env python3
"""
Анализ HAR-файла, снятого из Safari (Web Inspector → Network → Export).

Ищем эндпоинты Ленты: кешбэк, категории, офферы, история покупок, авторизация.

Использование:
    ./.venv/bin/python analyze_har.py [путь_к.har ...]
Без аргументов ищет *.har в папке проекта и в recon/.
"""
from __future__ import annotations

import base64
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent

KEYS = (
    "cashback", "bonus", "categor", "offer", "promo", "loyalty",
    "transaction", "purchase", "receipt", "order", "history",
    "profile", "auth", "login", "user", "card", "wallet", "balance",
)

SKIP_EXT = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".woff", ".woff2", ".ttf", ".css", ".js", ".mp4", ".map",
)


def find_hars(args: list[str]) -> list[Path]:
    if args:
        return [Path(a) for a in args]
    found: list[Path] = []
    for pat in ("*.har", "recon/*.har", "recon/logs/*.har"):
        found += sorted(BASE.glob(pat))
    return found


def header(headers, name: str) -> str:
    for h in headers or []:
        if (h.get("name") or "").lower() == name.lower():
            return h.get("value", "")
    return ""


def body_text(entry: dict) -> str:
    content = (entry.get("response") or {}).get("content") or {}
    text = content.get("text")
    if not text:
        return ""
    if content.get("encoding") == "base64":
        try:
            text = base64.b64decode(text).decode("utf-8", "replace")
        except Exception:
            return ""
    return text


def norm_path(url: str) -> str:
    p = urlparse(url)
    path = re.sub(r"/\d+(?=/|$)", "/{id}", p.path)
    path = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{8,}", "{uuid}", path)
    return f"{p.netloc}{path}"


def is_api(entry: dict) -> bool:
    resp = entry.get("response") or {}
    req = entry.get("request") or {}
    mime = ((resp.get("content") or {}).get("mimeType") or "").lower()
    url = (req.get("url") or "").lower()
    if any(url.split("?")[0].endswith(ext) for ext in SKIP_EXT):
        return False
    if "json" in mime:
        return True
    if (entry.get("resourceType") or "").lower() in ("xhr", "fetch"):
        return True
    if "json" in header(req.get("headers"), "accept").lower():
        return True
    return "json" in header(req.get("headers"), "content-type").lower()


def preview(body: str, limit: int = 1500) -> str:
    try:
        body = json.dumps(json.loads(body), ensure_ascii=False, indent=2)
    except Exception:
        pass
    return "  " + body[:limit].replace("\n", "\n  ")


def main() -> None:
    hars = find_hars(sys.argv[1:])
    if not hars:
        print("HAR-файлы не найдены.")
        print("Укажи путь:  ./.venv/bin/python analyze_har.py путь/файл.har")
        return

    rows: list[dict] = []
    for h in hars:
        try:
            data = json.loads(h.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"[skip] {h}: {e}")
            continue
        rows += (data.get("log") or {}).get("entries") or []

    if not rows:
        print("В HAR нет записей.")
        return

    hosts: dict[str, int] = defaultdict(int)
    for e in rows:
        hosts[urlparse(e["request"]["url"]).netloc] += 1

    print("=== Хосты ===")
    for host, n in sorted(hosts.items(), key=lambda kv: -kv[1]):
        print(f"  {n:5}  {host}")

    groups: dict[str, list[dict]] = defaultdict(list)
    for e in rows:
        if is_api(e):
            groups[norm_path(e["request"]["url"])].append(e)

    print(f"\n=== Кандидаты в API === (записей {len(rows)}, API-эндпоинтов {len(groups)})\n")
    ordered = sorted(
        groups.items(),
        key=lambda kv: (not any(k in kv[0].lower() for k in KEYS), -len(kv[1])),
    )
    for key, items in ordered:
        e = items[0]
        req = e.get("request") or {}
        resp = e.get("response") or {}
        hit = any(k in key.lower() for k in KEYS)
        mark = "   <<< похоже на нужное" if hit else ""
        print(
            f"[{req.get('method', '?'):6}] {key}   "
            f"(x{len(items)}, status {resp.get('status', '?')}){mark}"
        )
        text = body_text(e)
        if text:
            print(preview(text))
        print()


if __name__ == "__main__":
    main()
