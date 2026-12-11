#!/usr/bin/env python3
"""
Собирает чистый zip для друзей: только код, без личных данных.

Исключается всё личное: data/, mail/, recon/, report.html, .venv/, кэши.
Запуск:
    ./.venv/bin/python prepare_share.py
    # → dist/lenta-cashback.zip
"""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent

FILES = [
    "app.py",
    "run.sh",
    "run.bat",
    "setup.sh",
    "setup.bat",
    "prepare_share.py",
    "requirements.txt",
    "requirements-recon.txt",
    "README.md",
    "custom_rules.json",
    # desktop-оболочка (исходники; node_modules/backend/release не включаем)
    "desktop/main.js",
    "desktop/package.json",
    "desktop/package-lock.json",
    "desktop/build_backend.sh",
    "desktop/build_backend.bat",
    "desktop/README.md",
    ".gitignore",
    # сбор данных
    "extract_auth.py",
    "check_session.py",
    "collect.py",
    "lenta_api.py",
    "enrich.py",
    "gmail_fetch.py",
    "parse_receipts.py",
    "receipts_to_data.py",
    "taxcom.py",
    # разбор
    "dataset.py",
    "families.py",
    "forecast.py",
    "bonus.py",
    "recommend.py",
    "report.py",
    "ramp.py",
    # разведка
    "analyze_har.py",
    "analyze_log.py",
    "recon.py",
]
DIRS = ["templates", "static"]
SKIP_NAMES = {".DS_Store", "Thumbs.db"}


def main() -> None:
    ap = argparse.ArgumentParser(description="Собрать zip без личных данных")
    ap.add_argument("--out", default="dist/lenta-cashback.zip")
    args = ap.parse_args()

    out = (BASE / args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    files: list[Path] = []
    for name in FILES:
        p = BASE / name
        if p.exists():
            files.append(p)
    for d in DIRS:
        for p in sorted((BASE / d).rglob("*")):
            if p.is_file() and p.name not in SKIP_NAMES:
                files.append(p)

    # защита: никаких личных путей
    for p in files:
        rel = p.relative_to(BASE)
        if rel.parts[0] in {"data", "mail", "recon", ".venv", "dist"}:
            raise SystemExit(f"Отказ: личный путь в сборке: {rel}")

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(BASE))

    size_kb = out.stat().st_size / 1024
    print(f"Готово: {out}  ({size_kb:,.0f} КБ, файлов: {len(files)})")
    print("Личные данные не включены.")


if __name__ == "__main__":
    main()
