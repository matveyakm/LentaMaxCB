#!/usr/bin/env bash
# Первичная установка (macOS/Linux): ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -r requirements.txt

echo
echo "Готово. Запуск интерфейса: ./run.sh"
