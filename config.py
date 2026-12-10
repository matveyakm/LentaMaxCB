#!/usr/bin/env python3
"""
Единые пути проекта.

Код (templates/static/custom_rules.json) лежит в CODE_DIR — в собранном
приложении это ресурсы bundle. Данные (data/recon/mail/report.html) — в
writable app-data: Application Support (macOS), AppData (Windows),
~/.local/share (Linux). Путь можно переопределить LENTA_HOME.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent


def _default_home() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "LentaCashback"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home()) / "LentaCashback"
    base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "LentaCashback"


# из исходников данные лежат рядом с кодом (как раньше);
# в собранном приложении — в writable app-data (или LENTA_HOME)
if getattr(sys, "frozen", False):
    HOME = Path(os.environ.get("LENTA_HOME") or _default_home())
else:
    HOME = Path(os.environ.get("LENTA_HOME") or CODE_DIR)
DATA = HOME / "data"
RECON = HOME / "recon"
MAIL = HOME / "mail"
for _d in (HOME, DATA, RECON, MAIL):
    _d.mkdir(parents=True, exist_ok=True)

REPORT = HOME / "report.html"

# пользовательские правила: копируем дефолтные из bundle при первом запуске
RULES = HOME / "custom_rules.json"
_DEFAULT_RULES = CODE_DIR / "custom_rules.json"
if _DEFAULT_RULES.exists() and not RULES.exists():
    try:
        RULES.write_text(_DEFAULT_RULES.read_text(encoding="utf-8"), encoding="utf-8")
    except Exception:
        pass
