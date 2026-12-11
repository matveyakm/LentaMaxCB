#!/usr/bin/env python3
"""
Реальная проверка сессии Ленты.

Делает один запрос к API и кэширует результат в recon/session.json, чтобы
интерфейс не показывал «сессия подключена» только по наличию auth.json.

Запуск:
    ./.venv/bin/python check_session.py
"""
from __future__ import annotations

import json
import time

from config import RECON

AUTH = RECON / "auth.json"
OUT = RECON / "session.json"


def probe() -> dict:
    """Проверяет жива ли сессия и сохраняет статус. Не бросает исключений."""
    stamp = int(AUTH.stat().st_mtime) if AUTH.exists() else 0
    state: dict = {
        "ok": False,
        "checked_at": int(time.time()),
        "auth_mtime": stamp,
    }
    try:
        from lenta_api import LentaClient

        client = LentaClient()
        achievements = client.achievements()
        state["ok"] = True
        state["level"] = achievements.get("currentMonthLoyaltyLevel")
        state.pop("error", None)
    except Exception as e:  # noqa: BLE001
        state["error"] = f"{type(e).__name__}: {e}".strip()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def main() -> None:
    state = probe()
    if not state["ok"]:
        print(f"Сессия не работает: {state.get('error') or 'неизвестная ошибка'}")
        print("Загрузи свежий HAR, снятый в Safari на lenta.com, и повтори.")
        raise SystemExit(1)
    print(f"Сессия OK. Текущий уровень: {state.get('level')}")


if __name__ == "__main__":
    main()
