#!/usr/bin/env python3
"""
Достаёт SessionToken, cookies и шаблон заголовков из HAR (Safari)
и сохраняет в recon/auth.json для запросов через curl_cffi.

Внимание: auth.json — живая сессия. Он в .gitignore, никуда не отправляй.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from config import RECON

DEFAULT_HAR = RECON / "lenta.har"
OUT = RECON / "auth.json"


def latest_har() -> Path | None:
    """Самый свежий .har в recon (Safari может сохранить lenta2.har, lenta3.har…)."""
    try:
        hars = [p for p in RECON.glob("*.har") if p.is_file()]
    except OSError:
        return None
    if not hars:
        return None
    return max(hars, key=lambda p: p.stat().st_mtime)

# Эти заголовки не копируем в шаблон (ставим/вычисляем сами).
DROP = {"cookie", "sessiontoken", "content-length", "host", "connection"}


def find_auth_entry(entries: list[dict]) -> dict | None:
    cands: list[dict] = []
    for e in entries:
        low = {h["name"].lower() for h in e["request"].get("headers", [])}
        if {"sessiontoken", "cookie"} <= low and "/api-gateway/" in e["request"].get("url", ""):
            cands.append(e)
    if not cands:
        return None
    # предпочитаем /purchases — там полный набор кастомных заголовков
    for e in cands:
        url = e["request"]["url"]
        if "/v1/purchases" in url and "/details" not in url:
            return e
    return cands[0]


def parse_cookies(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main() -> None:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
    else:
        path = latest_har() or DEFAULT_HAR
    if not path.exists():
        print(f"Нет файла: {path}")
        raise SystemExit(1)

    entries = (json.loads(path.read_text(encoding="utf-8")).get("log") or {}).get("entries") or []
    e = find_auth_entry(entries)
    if not e:
        print("Не нашёл SessionToken + Cookie в HAR. Открой личный кабинет и пересними.")
        raise SystemExit(1)

    full = {h["name"]: h["value"] for h in e["request"]["headers"]}
    low = {k.lower(): v for k, v in full.items()}

    auth = {
        "session_token": low["sessiontoken"],
        "cookies": parse_cookies(low["cookie"]),
        "headers": {k: v for k, v in full.items() if k.lower() not in DROP},
        "user_agent": low.get("user-agent", ""),
        "referer": low.get("referer", "https://lenta.com/my-account/order/"),
        "saved_from": str(path),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(auth, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"OK: сохранено {OUT}")
    print(f"  session_token: {auth['session_token'][:6]}… (скрыто)")
    print(f"  cookies: {len(auth['cookies'])} шт., headers: {len(auth['headers'])} шт.")


if __name__ == "__main__":
    main()
