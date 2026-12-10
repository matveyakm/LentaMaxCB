#!/usr/bin/env python3
"""
Уровни «Любимые категории» по месяцам.

Баллы начисляются за все покупки в категории с начала месяца (ретроактивно),
поэтому важен уровень к концу месяца, а не день его достижения.

Пороги (накопительная сумма покупок за месяц):
    уровень 1 — 2 000 ₽
    уровень 2 — 5 000 ₽
    уровень 3 — 10 500 ₽
    уровень 4 — 15 500 ₽
    уровень 5 — 25 000 ₽

Запуск:
    ./.venv/bin/python ramp.py
    ./.venv/bin/python ramp.py --thresholds 2000,5000,10500,15500,25000

Рекомендацию категорий под ожидаемый уровень даёт recommend.py.
"""
from __future__ import annotations

import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date

import dataset

DEFAULT_THRESHOLDS = [2000, 5000, 10500, 15500, 25000]


def main() -> None:
    ap = argparse.ArgumentParser(description="Уровни по месяцам")
    ap.add_argument("--thresholds", default=None, help="пороги уровней 1..5 через запятую")
    ap.add_argument("--months", type=int, default=12, help="за сколько последних полных месяцев считать распределение")
    args = ap.parse_args()
    T = (
        [float(x) for x in args.thresholds.split(",") if x.strip()]
        if args.thresholds
        else [float(x) for x in DEFAULT_THRESHOLDS]
    )

    D = dataset.load()
    monthly: dict[str, float] = defaultdict(float)
    for o in D["orders"]:
        ds = o.get("DeliveryDate")
        if ds:
            d = date.fromisoformat(ds)
            monthly[f"{d.year}-{d.month:02d}"] += float(o.get("PaySum") or 0)

    all_mk = sorted(monthly)
    partial: set[str] = set()
    if all_mk:
        p0 = date.fromisoformat(D["period"]["start"])
        p1 = date.fromisoformat(D["period"]["end"])
        if p0.day > 1:
            partial.add(all_mk[0])
        y, m = map(int, all_mk[-1].split("-"))
        if p1.day < monthrange(y, m)[1]:
            partial.add(all_mk[-1])

    def level(x: float) -> int:
        return sum(1 for t in T if x >= t)

    print("месяц      траты      уровень")
    for mk in all_mk:
        mark = "  (неполный)" if mk in partial else ""
        print(f"{mk}  {monthly[mk]:9,.0f}   {level(monthly[mk])}{mark}")

    full = [mk for mk in all_mk if mk not in partial]
    recent = full[-args.months:]
    dist = Counter(level(monthly[mk]) for mk in recent)
    print(f"\nраспределение уровней за последние {len(recent)} полных мес:", dict(sorted(dist.items())))
    if recent:
        print(f"средние траты/мес: {sum(monthly[mk] for mk in recent) / len(recent):,.0f} ₽")
    if dist:
        print(f"ожидаемый уровень к концу месяца (мода): {dist.most_common(1)[0][0]}")


if __name__ == "__main__":
    main()
