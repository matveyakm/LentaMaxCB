@echo off
chcp 65001 >nul
cd /d %~dp0\..

.venv\Scripts\pip install --quiet pyinstaller

.venv\Scripts\pyinstaller --noconfirm --clean --onedir --name lenta-backend ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  --add-data "custom_rules.json;." ^
  --collect-all pymorphy3 ^
  --collect-all curl_cffi ^
  --collect-all matplotlib ^
  --hidden-import app --hidden-import config --hidden-import tasks ^
  --hidden-import collect --hidden-import extract_auth --hidden-import check_session --hidden-import lenta_api ^
  --hidden-import gmail_fetch --hidden-import parse_receipts --hidden-import receipts_to_data ^
  --hidden-import dataset --hidden-import recommend --hidden-import forecast ^
  --hidden-import bonus --hidden-import report --hidden-import families --hidden-import taxcom ^
  --hidden-import enrich --hidden-import ramp ^
  app.py

if exist desktop\backend rmdir /s /q desktop\backend
mkdir desktop\backend
xcopy /E /I /Y dist\lenta-backend desktop\backend

echo Готово: desktop\backend\lenta-backend.exe
