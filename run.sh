#!/usr/bin/env bash
# Запуск веб-интерфейса: ./run.sh  (или ./run.sh --port 8080 --no-browser)
set -euo pipefail
cd "$(dirname "$0")"
exec ./.venv/bin/python app.py "$@"
