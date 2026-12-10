#!/usr/bin/env python3
"""
Сбор данных Ленты в data/data.json:
  - доступные категории кешбэка (ставка, id, pageId)
  - история заказов за период + позиции каждого заказа

Позиции кэшируются в data/details_cache.json, чтобы не дёргать API повторно.

Запуск:
    ./.venv/bin/python collect.py [месяцев=6]
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from lenta_api import LentaClient

from config import DATA

OUT = DATA / "data.json"
CACHE = DATA / "details_cache.json"


def load_cache() -> dict:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_cache(cache: dict) -> None:
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    # по умолчанию тянем максимально возможную историю (10 лет); API вернёт что есть
    months = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    end = date.today()
    start = end - timedelta(days=30 * months)

    c = LentaClient()

    print("Категории кешбэка…")
    cats = c.get("/api-gateway/v1/users/loyalty/categories").json()

    print("Уровень лояльности…")
    try:
        achievements = c.achievements()
    except Exception as e:  # noqa: BLE001
        print(f"  ! не удалось получить уровень: {e}")
        achievements = {}

    print("История начислений баллов…")
    bonus_start = end - timedelta(days=30 * 120)
    bonus_items: list[dict] = []
    boffset = 0
    while True:
        try:
            bh = c.bonus_history(
                bonus_start.isoformat(), end.isoformat(), limit=100, offset=boffset
            )
        except Exception as e:  # noqa: BLE001
            print(f"  ! не удалось получить историю баллов: {e}")
            break
        batch = bh.get("items") or bh.get("Items") or []
        bonus_items += batch
        print(f"  получено {len(batch)} (всего {len(bonus_items)})")
        if len(batch) < 100:
            break
        boffset += len(batch)
        time.sleep(0.2)
    if bonus_items:
        print("  поля первой записи:", list(bonus_items[0].keys()))

    print(f"История заказов {start} … {end} …")
    orders: list[dict] = []
    offset = 0
    limit = 50
    while True:
        p = c.purchases(start.isoformat(), end.isoformat(), limit=limit, offset=offset)
        batch = p.get("OrderList") or []
        orders += batch
        print(f"  получено {len(batch)} (всего {len(orders)})")
        if len(batch) < limit:
            break
        offset += len(batch)
        time.sleep(0.2)

    cache = load_cache()
    fresh = 0
    for o in orders:
        oid = o.get("Id")
        if not oid:
            continue
        if oid in cache:
            o["_items"] = cache[oid]
            continue
        try:
            d = c.purchase_details(oid)
            lst = (d.get("OrderList") or [{}])[0].get("OrderItemList") or []
            items = [
                {
                    "Id": i.get("Id"),
                    "Name": i.get("Name"),
                    "Price": i.get("Price"),
                    "Quantity": i.get("Quantity"),
                    "PositionValue": i.get("PositionValue"),
                }
                for i in lst
            ]
        except Exception as e:  # noqa: BLE001
            print(f"  ! детали {oid}: {e}")
            items = []
        o["_items"] = items
        cache[oid] = items
        fresh += 1
        time.sleep(0.15)
    save_cache(cache)

    payload = {
        "generated_at": date.today().isoformat(),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "categories": cats,
        "achievements": achievements,
        "orders": orders,
        "bonus_history": bonus_items,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA / "bonus_history_raw.json").write_text(
        json.dumps(bonus_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    n_items = sum(len(o.get("_items") or []) for o in orders)
    print(f"\nГотово: {OUT}")
    print(f"  заказов: {len(orders)}, позиций: {n_items} (догружено деталей: {fresh})")
    print(f"  доступных категорий: {len(cats.get('availableCategories') or [])}")
    print(f"  начислений баллов: {len(bonus_items)}")


if __name__ == "__main__":
    main()
