#!/usr/bin/env python3
"""
Автоматическая «товарная группа» из названия позиции.

Идея: это не первые 1–2 слова (второе часто бренд: «Сыр PRESIDENT»), а первое
существительное (лемма) — «Молодая кукуруза» → «кукуруза», «Форель слабосолёная»
→ «форель». Плюс словарь сокращений из чеков («шок» → шоколад, «нап» → напиток).
"""
from __future__ import annotations

import re
from functools import lru_cache

import pymorphy3

_M = pymorphy3.MorphAnalyzer()

# леммы, которые некрасиво смотрятся в отчёте
DISPLAY = {
    "томат": "томаты",
    "пельмень": "пельмени",
    "печение": "печенье",
    "сырок": "сырки",
}

ABBR = {
    "шок": "шоколад",
    "шокол": "шоколад",
    "нап": "напиток",
    "напит": "напиток",
    "мор": "мороженое",
    "морож": "мороженое",
    "бат": "батончик",
    "сырк": "сырок",
    "мас": "масло",
    "масл": "масло",
    "конд": "кондитерские изделия",
    "сгущ": "сгущённое молоко",
}


@lru_cache(maxsize=None)
def family(name: str) -> str:
    tokens = re.findall(r"[a-zа-яё0-9]+", (name or "").lower())
    if not tokens:
        return "—"
    if tokens[:2] == ["н", "р"] or tokens[0] in ("н-р", "нр"):
        return "набор"
    first = tokens[0]
    if first in ABBR:
        return ABBR[first]
    for t in tokens[:5]:
        p = _M.parse(t)[0]
        if "NOUN" in p.tag:
            lemma = p.normal_form
            lemma = ABBR.get(lemma, lemma)
            return DISPLAY.get(lemma, lemma)
    first = ABBR.get(first, first)
    return DISPLAY.get(first, first)


if __name__ == "__main__":
    import dataset
    from collections import defaultdict

    D = dataset.load()
    items = [it for o in D["orders"] for it in (o.get("_items") or [])]
    g: dict[str, list] = defaultdict(lambda: [0, 0.0])
    for it in items:
        f = family(it.get("Name") or "")
        v = float(it.get("PositionValue") or 0)
        g[f][0] += 1
        g[f][1] += v
    print(f"групп: {len(g)}, позиций: {len(items)}")
    for k, (c, v) in sorted(g.items(), key=lambda kv: -kv[1][1])[:35]:
        print(f"  {v:9,.0f} x{c:3}  {k}")
