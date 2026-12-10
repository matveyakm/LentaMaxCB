#!/usr/bin/env python3
"""
Выполнение задач внутри процесса приложения.

Нужно для упакованного desktop-приложения: там нет отдельных .py-файлов и
python-интерпретатора для subprocess. Задачи импортируются и вызываются как
функции; stdout/stderr перехватываются в лог задачи.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import os
import sys
import traceback
from collections.abc import Callable


def _reload_data_modules() -> None:
    # данные читаются на импорте — перезагружаем, чтобы задачи видели свежие файлы
    for name in ("dataset", "recommend"):
        mod = sys.modules.get(name)
        if mod is not None:
            try:
                importlib.reload(mod)
            except Exception:
                pass


def run(
    module: str,
    args: list[str],
    env: dict | None = None,
    log: Callable[[str], None] | None = None,
) -> int:
    _reload_data_modules()
    old_argv = sys.argv
    old_env: dict[str, str | None] = {}
    if env:
        for k, v in env.items():
            old_env[k] = os.environ.get(k)
            os.environ[k] = str(v)
    sys.argv = [module] + [str(a) for a in args]
    buf = io.StringIO()
    code = 0
    try:
        mod = importlib.import_module(module)
        try:
            mod = importlib.reload(mod)
        except Exception:
            pass
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            mod.main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception:
        buf.write(traceback.format_exc())
        code = 1
    finally:
        sys.argv = old_argv
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if log:
            log(buf.getvalue())
    return code
