#!/usr/bin/env python3
"""
Разведка API Ленты.

Запускает Chrome с отдельным постоянным профилем и логирует все
XHR/fetch/JSON-ответы в recon/logs/*.jsonl.

Ты руками логинишься, открываешь «Категории кешбэка» и «Историю покупок»,
затем закрываешь окно Chrome. Скрипт сохраняет лог и завершается.

После этого запусти анализ:  ./.venv/bin/python analyze_log.py

ВАЖНО: профиль браузера и лог содержат твою сессию и личные данные.
Не коммить их и не отправляй целиком наружу (см. .gitignore).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "recon" / "profile"
LOGS = BASE / "recon" / "logs"
LOGS.mkdir(parents=True, exist_ok=True)

START_URL = os.environ.get("LENTA_START_URL", "https://lenta.com/")
MAX_BODY = 200_000  # символов на ответ
LOG_PATH = LOGS / f"network_{datetime.now():%Y%m%d_%H%M%S}.jsonl"

# Эти типы ресурсов не нужны для поиска API.
SKIP_TYPES = {"image", "font", "media", "stylesheet"}


def should_log(resp) -> bool:
    req = resp.request
    rt = req.resource_type
    if rt in SKIP_TYPES:
        return False
    if rt in {"xhr", "fetch"}:
        return True
    ct = (resp.headers.get("content-type") or "").lower()
    return "json" in ct or "text/plain" in ct


def main() -> None:
    print(f"Лог: {LOG_PATH}")
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE),
                channel="chrome",
                headless=False,
                no_viewport=True,
                args=["--start-maximized"],
            )
        except Exception as e:  # noqa: BLE001
            print("Не удалось запустить Chrome (channel='chrome'):", e)
            print("Поставь браузер Playwright:  ./.venv/bin/playwright install chromium")
            raise SystemExit(1)

        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        seen: set[tuple[str, str]] = set()

        def on_response(resp) -> None:
            try:
                if not should_log(resp):
                    return
                req = resp.request
                key = (req.method, resp.url)
                if key in seen:
                    return
                seen.add(key)

                entry = {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "method": req.method,
                    "url": resp.url,
                    "status": resp.status,
                    "resource_type": req.resource_type,
                    "content_type": resp.headers.get("content-type", ""),
                }
                body = resp.text()
                if body:
                    if len(body) <= MAX_BODY:
                        entry["body"] = body
                    else:
                        entry["body"] = body[:MAX_BODY]
                        entry["body_truncated"] = True

                with LOG_PATH.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")

                flag = "  [JSON]" if "json" in entry["content_type"] else ""
                print(f"{req.method:6} {resp.status} {req.resource_type:9} {resp.url}{flag}")
            except Exception:
                # обрыв соединения/редирект/закрытие контекста — не критично
                pass

        page.on("response", on_response)
        page.goto(START_URL, wait_until="domcontentloaded")

        print(
            "\n=== ЧТО ДЕЛАТЬ ===\n"
            "1) Войди в аккаунт Ленты (логин/пароль/код — всё руками, креды скрипт не трогает).\n"
            "2) Открой раздел выбора категорий кешбэка и пощёлкай категории.\n"
            "3) Открой историю/чеки покупок, пролистай 2–3 месяца.\n"
            "4) Закрой окно Chrome — лог сохранится, скрипт завершится.\n"
        )
        try:
            while ctx.pages:
                time.sleep(0.5)
        except Exception:
            pass

    print(f"\nГотово. Лог: {LOG_PATH}")
    print("Дальше:  ./.venv/bin/python analyze_log.py")


if __name__ == "__main__":
    main()
