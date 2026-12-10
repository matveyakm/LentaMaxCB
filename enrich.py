#!/usr/bin/env python3
"""
Догрузка категорий товаров в data/product_categories.json.

Устойчива к rate-limit (429): мягкий темп, ретраи, сохранение каждые 10 товаров.
Можно запускать повторно — продолжит с того же места.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from lenta_api import LentaClient

from config import DATA as DATA_DIR

PC = DATA_DIR / "product_categories.json"
DATA = json.loads((DATA_DIR / "data.json").read_text(encoding="utf-8"))


def main() -> None:
    pc: dict = json.loads(PC.read_text(encoding="utf-8")) if PC.exists() else {}
    ids = sorted(
        {
            str(i["Id"])
            for o in DATA["orders"]
            for i in (o.get("_items") or [])
            if i.get("Id") is not None
        }
    )
    todo = [pid for pid in ids if not pc.get(pid)]
    print(f"Всего товаров: {len(ids)} | догрузить: {len(todo)}")
    if not todo:
        print("Всё уже загружено.")
        return

    c = LentaClient()
    done = empty_hard = 0
    for pid in todo:
        outcome = None  # "ok" | "no_cats" | "ratelimit"
        for attempt in range(4):
            try:
                p = c.get(f"/api-gateway/v1/catalog/items/{pid}").json()
                pc[pid] = [
                    {"id": x.get("id"), "level": x.get("level"),
                     "name": x.get("name"), "parentId": x.get("parentId")}
                    for x in p.get("categories", [])
                ]
                outcome = "ok"
                break
            except Exception as e:  # noqa: BLE001
                if "429" in str(e) and attempt < 3:
                    time.sleep(3 * (attempt + 1))
                    continue
                if "429" in str(e):
                    outcome = "ratelimit"
                else:
                    pc[pid] = []
                    outcome = "no_cats"
                break

        if outcome == "ratelimit":
            empty_hard += 1  # не кэшируем — попробуем в следующий запуск
        done += 1

        if done % 10 == 0:
            PC.write_text(json.dumps(pc, ensure_ascii=False), encoding="utf-8")
            empties = sum(1 for v in pc.values() if not v)
            print(f"  {done}/{len(todo)}  (пустых в кэше: {empties}, 429-стоп: {empty_hard})")
        time.sleep(0.6 + random.random() * 0.3)

    PC.write_text(json.dumps(pc, ensure_ascii=False), encoding="utf-8")
    print(f"Готово. Обработано: {done}, пустых в кэше: {sum(1 for v in pc.values() if not v)}")
    if empty_hard:
        print(f"Не догружено из-за 429: {empty_hard} — запусти ещё раз позже.")


if __name__ == "__main__":
    main()
