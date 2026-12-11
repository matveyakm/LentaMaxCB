#!/usr/bin/env python3
"""
Веб-интерфейс проекта «Лента: кешбэк и статистика».

Запуск:
    ./.venv/bin/python app.py
Откроется http://127.0.0.1:5000

Всё локально: HAR, пароль приложения Gmail и чеки не покидают машину.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
import zipfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.utils import secure_filename

import tasks
from config import CODE_DIR, DATA, HOME, MAIL, RECON
from extract_auth import latest_har
from check_session import probe as probe_session

app = Flask(
    __name__,
    template_folder=str(CODE_DIR / "templates"),
    static_folder=str(CODE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024**3  # 2 ГБ на Takeout

JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


# ------------------------------------------------------------------ статус
def _json_len(path: Path, key: str | None = None) -> int:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        if key:
            obj = obj.get(key) or []
        return len(obj) if isinstance(obj, list) else 1
    except Exception:
        return 0


def _status() -> dict:
    report = HOME / "report.html"
    har = latest_har()
    auth = RECON / "auth.json"
    har_mtime = int(har.stat().st_mtime) if har else 0
    auth_mtime = int(auth.stat().st_mtime) if auth.exists() else 0
    # auth считается актуальным, только если он извлечён не раньше последнего HAR
    auth_fresh = bool(har and auth_mtime and auth_mtime >= har_mtime)
    session = _session_cache(auth_mtime) if auth_fresh else None

    if auth_fresh and (
        not session or time.time() - int(session.get("checked_at") or 0) > 600
    ):
        _probe_session_async()

    return {
        "auth": auth_fresh,
        "har": bool(har),
        "har_name": har.name if har else "",
        "session_ok": session.get("ok") if session else None,
        "session_level": session.get("level") if session else None,
        "session_checked_at": session.get("checked_at") if session else 0,
        "session_error": session.get("error") if session else "",
        "eml": len(list(MAIL.rglob("*.eml"))),
        "mbox": len(list(MAIL.rglob("*.mbox"))),
        "receipts": _json_len(DATA / "receipts.json"),
        "api_orders": _json_len(DATA / "data.json", "orders"),
        "report": report.exists(),
        "report_mtime": int(report.stat().st_mtime) if report.exists() else 0,
        "recommendation": (DATA / "recommendation.json").exists(),
    }


def _session_cache(auth_mtime: int) -> dict | None:
    try:
        state = json.loads((RECON / "session.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    if int(state.get("auth_mtime") or 0) != auth_mtime:
        return None
    return state


_PROBE_LOCK = threading.Lock()
_PROBING = False


def _probe_session_async() -> None:
    """Проверяет сессию в фоне, чтобы /api/status отвечал мгновенно."""
    global _PROBING
    with _PROBE_LOCK:
        if _PROBING:
            return
        _PROBING = True

    def work() -> None:
        global _PROBING
        try:
            probe_session()
        except Exception:
            pass
        finally:
            with _PROBE_LOCK:
                _PROBING = False

    threading.Thread(target=work, daemon=True).start()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    return jsonify(_status())


@app.get("/api/recommendation")
def api_recommendation():
    p = DATA / "recommendation.json"
    if not p.exists():
        return jsonify(error="not_ready"), 404
    return jsonify(json.loads(p.read_text(encoding="utf-8")))


@app.get("/report")
def report():
    if not (HOME / "report.html").exists():
        return "Отчёт ещё не построен", 404
    return send_from_directory(str(HOME), "report.html")


# ------------------------------------------------------------------ задачи
def _start_job(task: str, steps: list[tuple[str, list[str]]], env_extra: dict | None = None) -> str:
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "task": task, "status": "running", "log": "", "returncode": None}
    with LOCK:
        JOBS[jid] = job

    def worker() -> None:
        def emit(text: str) -> None:
            job["log"] += text

        for module, args in steps:
            job["log"] += f"\n$ {module} {' '.join(args)}\n"
            code = tasks.run(module, args, env_extra, log=emit)
            if code != 0:
                job["status"] = "error"
                job["returncode"] = code
                return
        job["status"] = "done"

    threading.Thread(target=worker, daemon=True).start()
    return jid


@app.get("/api/job/<jid>")
def api_job(jid: str):
    job = JOBS.get(jid)
    if not job:
        return jsonify(error="not_found"), 404
    return jsonify(job)


@app.post("/api/run")
def api_run():
    data = request.get_json(silent=True) or {}
    task = data.get("task")
    try:
        months = str(int(data.get("months") or 120))
    except Exception:
        months = "6"
    env = None

    if task == "collect":
        steps = [("collect", [months]), ("bonus", [])]
    elif task == "auth":
        steps = [("extract_auth", [])]
    elif task == "check":
        steps = [("check_session", [])]
    elif task == "har_connect":
        steps = [("extract_auth", []), ("collect", [months]), ("bonus", [])]
    elif task == "gmail":
        user = (data.get("gmail_user") or "").strip()
        pwd = data.get("gmail_password") or ""
        if not user or not pwd:
            return jsonify(error="нужны Gmail и пароль приложения"), 400
        env = {"GMAIL_USER": user, "GMAIL_APP_PASSWORD": pwd}
        steps = [("gmail_fetch", []), ("parse_receipts", []), ("receipts_to_data", [])]
    elif task == "parse_all":
        steps = [("parse_receipts", []), ("receipts_to_data", [])]
    elif task == "parse":
        steps = [("parse_receipts", [])]
    elif task == "receipts":
        steps = [("receipts_to_data", [])]
    elif task == "recommend":
        model = data.get("model") or "auto"
        target = data.get("target") or "current"
        steps = [("recommend", ["--model", model, "--target", target,
                                "--months", months, "--no-enrich"])]
    elif task == "enrich":
        steps = [("enrich", [])]
    elif task == "report":
        rmonths = str(int(data.get("months") or 0))
        steps = [("bonus", []), ("report", ["--months", rmonths])]
    elif task == "all":
        steps = [
            ("extract_auth", []),
            ("collect", [months]),
            ("bonus", []),
            ("parse_receipts", []),
            ("receipts_to_data", []),
            ("recommend", ["--model", "auto", "--target", "current", "--months", months, "--no-enrich"]),
            ("report", ["--months", "0"]),
        ]
    else:
        return jsonify(error="unknown task"), 400

    return jsonify(job_id=_start_job(task, steps, env))


# ------------------------------------------------------------------ загрузки
@app.post("/api/upload/har")
def upload_har():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="нет файла"), 400
    f.save(RECON / "lenta.har")
    # старый результат проверки больше не относится к этому HAR
    (RECON / "session.json").unlink(missing_ok=True)
    return jsonify(ok=True, name=f.filename)


def _extract_archive(path: Path) -> int:
    n = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            base = Path(info.filename).name
            low = base.lower()
            if not (low.endswith(".mbox") or low.endswith(".eml")):
                continue
            target = MAIL / base
            if target.exists():
                target = MAIL / (uuid.uuid4().hex[:6] + "_" + base)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            n += 1
    return n


@app.post("/api/remove/har")
def remove_har():
    removed = []
    paths = list(RECON.glob("*.har")) + [RECON / "auth.json", RECON / "session.json"]
    for p in paths:
        if p.exists():
            p.unlink()
            removed.append(p.name)
    return jsonify(ok=True, removed=removed)


@app.post("/api/remove/mail")
def remove_mail():
    removed = 0
    if MAIL.exists():
        for p in MAIL.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() in {".eml", ".mbox"} or p.name in {
                "_summary.json", "_sample.html", "_sample.txt"
            }:
                p.unlink()
                removed += 1
    for name in ("receipts.json", "receipts.csv", "receipts_meta.json"):
        p = DATA / name
        if p.exists():
            p.unlink()
            removed += 1
    return jsonify(ok=True, removed=removed)


@app.post("/api/upload/takeout")
def upload_takeout():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="нет файла"), 400
    name = secure_filename(f.filename) or f"takeout_{uuid.uuid4().hex[:6]}.bin"
    tmp = MAIL / name
    f.save(tmp)
    if name.lower().endswith(".zip"):
        cnt = _extract_archive(tmp)
        tmp.unlink(missing_ok=True)
        return jsonify(ok=True, extracted=cnt)
    return jsonify(ok=True, saved=name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Веб-интерфейс «Лента: кешбэк»")
    parser.add_argument("--port", type=int, default=5050, help="порт (по умолчанию 5050)")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Открой {url}")
    app.run(host="127.0.0.1", port=args.port, debug=False, threaded=True)
