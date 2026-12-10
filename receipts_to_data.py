#!/usr/bin/env python3
"""
Парсит чеки Ленты из mail/ (.eml/.mbox) в data/receipts.json и data/receipts.csv.

Использует taxcom.parse_receipt. Дубликаты писем отсекаются по подписи чека.

Запуск:
    ./.venv/bin/python receipts_to_data.py
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from parse_receipts import html_body, is_lenta, iter_messages
from taxcom import parse_receipt

from config import DATA

OUT_JSON = DATA / "receipts.json"
OUT_CSV = DATA / "receipts.csv"


def iso_date(d: str | None) -> str | None:
    if not d:
        return None
    for fmt in ("%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(d, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def main() -> None:
    receipts: list[dict] = []
    seen: set[tuple] = set()
    total_items = 0
    failed = 0

    for name, msg in iter_messages():
        if not is_lenta(msg):
            continue
        html = html_body(msg)
        if not html:
            failed += 1
            continue
        subj = str(msg.get("Subject") or "")
        r = parse_receipt(html, subj)

        date = iso_date(r.get("date"))
        time = r.get("time")
        total = r.get("total")
        items = r.get("items") or []
        if total is None:
            total = round(sum(i["total"] for i in items), 2)

        sig = (date, time, round(float(total or 0), 2), r.get("receipt_no"), len(items))
        if sig in seen:
            continue
        seen.add(sig)

        receipts.append(
            {
                "date": date,
                "time": time,
                "datetime": f"{date}T{time}:00" if date and time else None,
                "store": r.get("store"),
                "address": r.get("address"),
                "receipt_no": r.get("receipt_no"),
                "total": total,
                "items": items,
                "source": "email",
                "_file": name,
            }
        )
        total_items += len(items)

    receipts.sort(key=lambda x: (x["datetime"] or x["date"] or ""))
    OUT_JSON.write_text(json.dumps(receipts, ensure_ascii=False, indent=2), encoding="utf-8")

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "time", "store", "receipt_no", "op", "name", "qty", "price", "total"])
        for r in receipts:
            for it in r["items"]:
                w.writerow([r["date"], r["time"], r["store"], r["receipt_no"],
                            it.get("op"), it["name"], it["qty"], it["price"], it.get("total")])

    # сверка: сумма позиций против итога чека — ловит смену формата
    reconciled = zero = 0
    mismatched: list[dict] = []
    for r in receipts:
        s = round(sum(float(i.get("total") or 0) for i in r["items"]), 2)
        t = round(float(r.get("total") or 0), 2)
        if abs(s - t) <= 0.05:
            reconciled += 1
        elif t == 0 and s == 0:
            zero += 1
        else:
            mismatched.append({"date": r["date"], "time": r["time"],
                               "total": t, "items_sum": s, "items": len(r["items"])})

    meta = {
        "receipts": len(receipts),
        "items": total_items,
        "reconciled": reconciled,
        "zero_total": zero,
        "mismatched": len(mismatched),
        "mismatch_samples": mismatched[:20],
        "total_spend": round(sum(float(r["total"] or 0) for r in receipts), 2),
    }
    (DATA / "receipts_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    dates = [r["date"] for r in receipts if r["date"]]
    spent = sum((r["total"] or 0) for r in receipts)
    print(f"Чеков: {len(receipts)} | позиций: {total_items} | пропущено битых: {failed}")
    print(f"Сверка сумм: сошлись {reconciled}, нулевые/подарки {zero}, расхождения {len(mismatched)}")
    if mismatched:
        print("  Внимание: возможен другой формат чека — см. data/receipts_meta.json")
    if dates:
        print(f"Период: {min(dates)} … {max(dates)}")
    print(f"Сумма по чекам: {spent:,.2f} ₽")
    print(f"→ {OUT_JSON}")
    print(f"→ {OUT_CSV}")


if __name__ == "__main__":
    main()
