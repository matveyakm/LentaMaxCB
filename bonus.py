#!/usr/bin/env python3
"""
Аналитика баллов: факт vs расчёт по правилам vs максимум.

Формат ответа /users/loyalty/bonus/history (реальный):
  {comment, isOnline, operationType (add|payment), receipt, timestamp,
   value: {fractionPart, integerPart, value}}

- add     — начисление баллов за категорию (категория в comment);
- payment — списание баллов (скидка).

Факт — сумма add по месяцу покупки (дата из receipt, иначе timestamp).
Ожидаемо — 5% от трат в категориях, которые реально есть в начислениях.
Максимум — 5% от лучших N категорий (N = уровень за месяц) и 5% от всех трат.

Запуск:
    ./.venv/bin/python bonus.py
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import dataset
import recommend as R

from config import DATA

RAW = DATA / "bonus_history_raw.json"
OUT = DATA / "bonus_stats.json"

DATE_KEYS = ["timestamp", "date", "operationDate", "createdAt", "dateTime", "operationDateTime", "accrualDate"]
AMOUNT_KEYS = ["value", "amount", "points", "bonusAmount", "accrual", "sum"]
TITLE_KEYS = ["comment", "title", "name", "description"]
CAT_KEYS = ["category", "categoryName", "loyaltyCategory", "productCategory", "categoryTitle"]
TYPE_KEYS = ["operationType", "type", "operation", "direction"]

# названия категорий в начислениях → наши категории
CATEGORY_MAP = {
    "кондитерские изделия": "Сладости",
    "безалкогольные напитки": "Вода, соки, напитки",
    "молочные продукты": "Молоко, сливки",
    "пиво и слабый алкоголь": "Пиво, слабый алкоголь",
    "мясо": "Мясо",
}


def _first(d: dict, keys: list[str]):
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def _iso(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        ts = v / 1000 if v > 1e12 else v
        try:
            return date.fromtimestamp(ts).isoformat()
        except Exception:
            return None
    s = str(v)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s[:19], fmt).date().isoformat()
        except ValueError:
            pass
    return s[:10] if len(s) >= 10 else None


def _receipt_date(s) -> str | None:
    s = str(s or "")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def _amount(v):
    if isinstance(v, dict):
        v = v.get("value", v.get("integerPart"))
    try:
        return float(str(v).replace(",", ".")) if v is not None else None
    except ValueError:
        return None


def _category(it: dict, comment) -> str | None:
    c = _first(it, CAT_KEYS)
    if c:
        return str(c).strip()
    m = re.search(r'за категорию\s+"([^"]+)"', str(comment or ""), re.I)
    return m.group(1).strip() if m else None


def normalize(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        op = str(_first(it, TYPE_KEYS) or "").lower()
        comment = it.get("comment")
        amount = _amount(_first(it, AMOUNT_KEYS))
        purchase = _receipt_date(it.get("receipt"))
        ts = _iso(_first(it, DATE_KEYS))
        d = purchase or ts
        if not d:
            continue
        comment_l = str(comment or "").lower()
        if op == "payment":
            kind = "payment"
        elif "за категорию" in comment_l:
            kind = "category"
        else:
            kind = "promo"
        out.append(
            {
                "date": d,
                "timestamp": ts,
                "purchase_date": purchase,
                "amount": amount,
                "title": comment or _first(it, TITLE_KEYS),
                "category": _category(it, comment),
                "type": op,
                "kind": kind,
            }
        )
    return out


def load_raw() -> list[dict]:
    if RAW.exists():
        try:
            return json.loads(RAW.read_text(encoding="utf-8"))
        except Exception:
            return []
    try:
        return json.loads((DATA / "data.json").read_text(encoding="utf-8")).get("bonus_history") or []
    except Exception:
        return []


def build_stats() -> dict:
    items = normalize(load_raw())
    actual_total: dict[str, float] = defaultdict(float)
    actual_cat: dict[str, float] = defaultdict(float)
    actual_promo: dict[str, float] = defaultdict(float)
    debits: dict[str, float] = defaultdict(float)
    cats_by_month: dict[str, set[str]] = defaultdict(set)

    for x in items:
        mk = x["date"][:7]
        a = x["amount"] or 0.0
        if x["kind"] == "payment" or a < 0:
            debits[mk] += abs(a)
            continue
        actual_total[mk] += a
        if x["kind"] == "category":
            actual_cat[mk] += a
            if x["category"]:
                cat = CATEGORY_MAP.get(str(x["category"]).strip().lower(), str(x["category"]).strip())
                cats_by_month[mk].add(cat)
        else:
            actual_promo[mk] += a

    D = dataset.load()
    pc = R.load_pc()
    month_total: dict[str, float] = defaultdict(float)
    month_cat: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for o in D["orders"]:
        ds = o.get("DeliveryDate")
        if not ds:
            continue
        d = date.fromisoformat(ds)
        mk = f"{d.year}-{d.month:02d}"
        month_total[mk] += float(o.get("PaySum") or 0)
        for it in (o.get("_items") or []):
            v = float(it.get("PositionValue") or 0)
            cat = R.classify(pc.get(str(it.get("Id")), []), it.get("Name") or "") or "Прочее"
            month_cat[mk][cat] += v

    rows = []
    for mk in sorted(set(month_total) | set(actual_total) | set(debits)):
        total = month_total.get(mk, 0.0)
        lvl = R.month_level(total)
        cats = sorted(month_cat[mk].items(), key=lambda kv: -kv[1])
        topn = sum(v for _, v in cats[:lvl])
        max_topn = 0.05 * topn
        max_all = 0.05 * total

        expected = None
        sel = cats_by_month.get(mk)
        if sel:
            exp = 0.0
            for cat, v in month_cat[mk].items():
                cl = cat.lower()
                if any(s.lower() in cl or cl in s.lower() for s in sel):
                    exp += 0.05 * v
            expected = exp

        rows.append(
            {
                "month": mk,
                "level": lvl,
                "spend": round(total, 2),
                "actual": round(actual_total.get(mk, 0.0), 2),
                "actual_category": round(actual_cat.get(mk, 0.0), 2),
                "actual_promo": round(actual_promo.get(mk, 0.0), 2),
                "debits": round(debits.get(mk, 0.0), 2),
                "expected": None if expected is None else round(expected, 2),
                "max_topn": round(max_topn, 2),
                "max_topn_pct": round(max_topn / total * 100, 2) if total else 0.0,
                "max_all": round(max_all, 2),
                "categories": sorted(cats_by_month.get(mk, set())),
            }
        )

    recent = rows[-12:]
    summary = {
        "rows": len(rows),
        "actual": round(sum(r["actual"] for r in rows), 2),
        "actual_category": round(sum(r["actual_category"] for r in rows), 2),
        "actual_promo": round(sum(r["actual_promo"] for r in rows), 2),
        "debits": round(sum(r["debits"] for r in rows), 2),
        "expected": round(sum(r["expected"] for r in rows if r["expected"] is not None), 2),
        "max_topn": round(sum(r["max_topn"] for r in rows), 2),
        "max_all": round(sum(r["max_all"] for r in rows), 2),
        "max_topn_avg": round(sum(r["max_topn"] for r in rows) / max(len(rows), 1), 2),
        "max_topn_recent_12": round(sum(r["max_topn"] for r in recent) / max(len(recent), 1), 2),
    }
    return {"generated": date.today().isoformat(), "summary": summary, "rows": rows}


def main() -> None:
    if not load_raw():
        print(f"Нет истории начислений: {RAW} пуст.")
        print("Пересними HAR с валидной сессией и запусти collect.py.")
        return
    stats = build_stats()
    OUT.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    s = stats["summary"]
    print(f"Месяцев: {s['rows']} | факт: {s['actual']:,.0f} "
          f"(категории {s['actual_category']:,.0f}, промо {s['actual_promo']:,.0f}) "
          f"| списано: {s['debits']:,.0f} | макс (топ-N): {s['max_topn']:,.0f} "
          f"| макс (все): {s['max_all']:,.0f}")
    print(f"\n{'месяц':8} {'ур':>3} {'факт':>8} {'промо':>8} {'ожид':>8} {'максN':>8} {'максAll':>8}")
    for r in stats["rows"][-26:]:
        exp = "-" if r["expected"] is None else f"{r['expected']:,.0f}"
        print(f"{r['month']:8} {r['level']:>3} {r['actual_category']:>8,.0f} "
              f"{r['actual_promo']:>8,.0f} {exp:>8} {r['max_topn']:>8,.0f} {r['max_all']:>8,.0f}")
    print(f"\n→ {OUT}")


if __name__ == "__main__":
    main()
