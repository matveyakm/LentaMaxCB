#!/usr/bin/env python3
"""
Единый датасет для аналитики: API-заказы (data.json) + чеки из почты (receipts.json).

Дубликаты отсекаются по (дата, сумма): если чек из почты совпадает с API-заказом,
оставляем API-заказ (у него есть id товаров → точнее категории).

load() возвращает dict в формате data.json: period/categories/achievements/orders.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from config import DATA


def receipt_to_order(r: dict) -> dict:
    return {
        "DeliveryDate": r.get("date"),
        "DeliveryDateTime": r.get("datetime"),
        "PaySum": float(r.get("total") or 0),
        "Store": r.get("store"),
        "Source": "email",
        "_items": [
            {
                "Id": None,
                "Name": it.get("name"),
                "Price": it.get("price"),
                "Quantity": it.get("qty"),
                "PositionValue": it.get("total"),
            }
            for it in (r.get("items") or [])
        ],
    }


def load() -> dict:
    api_path = DATA / "data.json"
    rec_path = DATA / "receipts.json"

    api = json.loads(api_path.read_text(encoding="utf-8")) if api_path.exists() else {}
    receipts = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.exists() else []

    orders: list[dict] = list(api.get("orders") or [])
    for o in orders:
        o.setdefault("Source", "api")

    # сопоставляем чеки с API-заказами по (дата, сумма)
    used: set[int] = set()
    for o in orders:
        d = o.get("DeliveryDate")
        t = round(float(o.get("PaySum") or 0), 2)
        for i, r in enumerate(receipts):
            if i in used:
                continue
            if r.get("date") == d and round(float(r.get("total") or 0), 2) == t:
                used.add(i)
                break

    for i, r in enumerate(receipts):
        if i not in used:
            orders.append(receipt_to_order(r))

    orders.sort(key=lambda o: (o.get("DeliveryDate") or "", o.get("DeliveryDateTime") or ""))
    dates = [o["DeliveryDate"] for o in orders if o.get("DeliveryDate")]

    return {
        "generated_at": date.today().isoformat(),
        "period": {
            "start": min(dates) if dates else None,
            "end": max(dates) if dates else None,
        },
        "categories": api.get("categories") or {},
        "achievements": api.get("achievements") or {},
        "orders": orders,
        "sources": {
            "api_orders": len(api.get("orders") or []),
            "email_receipts": len(receipts),
            "matched": len(used),
            "total": len(orders),
        },
    }


if __name__ == "__main__":
    d = load()
    print(json.dumps(d["sources"], ensure_ascii=False))
    print("period:", d["period"])
    print("orders:", len(d["orders"]))
