#!/usr/bin/env python3
"""
Рекомендатор категорий кешбэка Ленты.

1) Подтягивает категории товаров из каталога (кэш data/product_categories.json).
2) Раскладывает траты из data/data.json по кешбэк-категориям.
3) Считает ожидаемую выгоду = ставка × средние траты в месяц.
4) Выбирает топ-5 категорий и сравнивает с прошлым выбором.

Запуск:
    ./.venv/bin/python recommend.py
"""
from __future__ import annotations

import argparse
import json
import time
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import forecast as F
from dataset import load as load_dataset
from lenta_api import LentaClient

from config import DATA, RULES

D = load_dataset()
PC_PATH = DATA / "product_categories.json"
RULES_PATH = RULES


def _load_custom_rules() -> dict[str, list[str]]:
    """Пользовательские правила: {"Категория": ["подстрока", ...]}."""
    try:
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, list[str]] = {}
    for cat, words in raw.items():
        if str(cat).startswith("_") or not isinstance(words, list):
            continue
        out[str(cat)] = [str(w).lower() for w in words]
    return out


CUSTOM_RULES = _load_custom_rules()

# Пороги уровней «Любимые категории»: накопительная сумма покупок за месяц.
LEVEL_THRESHOLDS = [2000, 5000, 10500, 15500, 25000]


def month_level(total: float) -> int:
    return sum(1 for t in LEVEL_THRESHOLDS if total >= t)


# Деревья каталога, которые не являются «настоящей» категорией товара.
SKIP_L1 = {
    "мурррчание и польза", "новый год", "праздничный стол", "сейчас сезон",
    "особенно выгодно", "новинки", "только в ленте", "мир азии",
    "товары до 99 рублей", "здоровое питание",
}


# ---------------------------------------------------------------- каталог
def load_pc() -> dict:
    if PC_PATH.exists():
        try:
            return json.loads(PC_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def fetch_missing(pc: dict) -> None:
    ids = sorted(
        {
            str(i["Id"])
            for o in D["orders"]
            for i in (o.get("_items") or [])
            if i.get("Id") is not None
        }
    )
    # пустые списки тоже перезагружаем: чаще всего это rate-limit (429), а не «нет категорий»
    missing = [pid for pid in ids if not pc.get(pid)]
    if not missing:
        return
    print(f"Догружаю категории товаров: {len(missing)} шт…")
    c = LentaClient()
    for n, pid in enumerate(missing, 1):
        chain: list[dict] = []
        for attempt in range(5):
            try:
                p = c.get(f"/api-gateway/v1/catalog/items/{pid}").json()
                chain = [
                    {"id": x.get("id"), "level": x.get("level"),
                     "name": x.get("name"), "parentId": x.get("parentId")}
                    for x in p.get("categories", [])
                ]
                break
            except Exception as e:  # noqa: BLE001
                if "429" in str(e) and attempt < 4:
                    time.sleep(2 * (attempt + 1))
                    continue
                chain = []
                break
        pc[pid] = chain
        if n % 25 == 0:
            print(f"  {n}/{len(missing)}")
        time.sleep(0.3)
    PC_PATH.write_text(json.dumps(pc, ensure_ascii=False), encoding="utf-8")


def main_chain(chain: list[dict]) -> tuple[str, list[str]]:
    """
    Возвращает (root_name, [имена подуровней без L1]) для основной ветки каталога.
    L1 исключаем намеренно: его общие слова («Молочные продукты, яйцо»,
    «Мясо и птица») иначе ломают классификацию.
    """
    if not chain:
        return "", []
    by_id = {c["id"]: c for c in chain}

    def root(c: dict) -> dict:
        seen = set()
        while c.get("parentId") in by_id and c["id"] not in seen:
            seen.add(c["id"])
            c = by_id[c["parentId"]]
        return c

    groups: dict[int, list[dict]] = defaultdict(list)
    for c in chain:
        groups[root(c)["id"]].append(c)

    chosen = None
    for rid, nodes in groups.items():
        if (by_id[rid].get("name") or "").lower() not in SKIP_L1:
            chosen = nodes
            break
    if chosen is None:
        chosen = next(iter(groups.values()))
    r = root(chosen[0])
    rid = r["id"]
    ref = [(c.get("name") or "").lower() for c in chosen if c.get("id") != rid]
    return (r.get("name") or "").lower(), ref


# ------------------------------------------------------------ классификация
def classify_by_name(name: str) -> str | None:
    n = (name or "").lower()
    # сначала пользовательские правила из custom_rules.json
    for cat, words in CUSTOM_RULES.items():
        if any(w in n for w in words):
            return cat
    if "корм" in n and ("кош" in n or "собак" in n):
        return "Зоотовары"
    rules = [
        (("кофе",), "Кофе, какао"),
        (("чай",), "Чай"),
        # «сырок/творож» раньше «сыра» и раньше «молочного шоколада»
        (("сырок", "творож", "творог", "сметан"), "Сметана, творог"),
        (("йогурт", "кефир", "айран", "ряженк"), "Кефир, йогурты"),
        (("яйц",), "Яйцо"),
        (("масло сливочн", "сливочное масло"), "Масло сливочное"),
        (("сыр",), "Сыры"),
        (("колбас", "сосиск", "ветчин", "бекон", "балык", "шейка"), "Колбасы"),
        (("кури", "кур ", "кур.", "индейк", "птиц", "бройлер", "голень"), "Птица"),
        (("рыб", "форел", "лосос", "селед", "сельд", "морепродукт", "кревет",
          "икра", "краб", "терпуг", "минтай", "палтус", "треска", "навага",
          "камбала", "тунец", "скумбри", "кальмар", "мидии"), "Рыба и морепродукты"),
        (("пельмен", "морож", "замороз", "delisse", "чистая линия"), "Заморозка"),
        (("мясо", "говядин", "свинин", "баранин", "телятин", "шницел",
          "котлет", "отбивн", "фарш"), "Мясо"),
        (("хлеб", "батон", "булк", "слойк", "выпечк"), "Хлеб, выпечка"),
        # «шок», «конд», «марм», «бат шок» — сокращения из чеков
        (("шок", "конд", "марм", "пудинг", "конфет", "драже", "батончик",
          "бат шок", "печень", "пирожн", "торт", "вафл", "мармелад",
          "карамел", "зефир", "халв"), "Сладости"),
        # молоко — после сладостей, чтобы «молочный шоколад» не уходил в молоко
        (("молок", "молоч", "сливк", "коктейль"), "Молоко, сливки"),
        (("чипс", "сухарик", "орех", "снек"), "Снэки, орехи, сухофрукты"),
        (("вода", "сок", "нап ", "нап.", "напит", "лимонад", "энергет", "кола"),
         "Вода, соки, напитки"),
        (("пиво", "сидр"), "Пиво, слабый алкоголь"),
        (("вино", "шампан", "игрист"), "Вино"),
        (("водка", "коньяк", "виски", "ром", "джин"), "Крепкий алкоголь"),
        (("макарон", "спагет", "лапш"), "Макароны"),
        (("рис", "греч", "круп", "овсян", "пшен"), "Крупы"),
        (("соус", "майонез", "кетчуп", "специ"), "Соусы"),
        (("масло",), "Масла растительные"),
        (("консерв", "кукуруз", "горош", "шпрот"), "Консервы"),
        (("овощ", "томат", "огурц", "картоф", "лук", "морков", "перец",
          "авокадо", "гриб"), "Овощи"),
        (("фрукт", "яблок", "банан", "манго", "апельсин", "груш", "виноград",
          "ягод", "голубик", "дын"), "Фрукты"),
        (("онигири", "кулинар"), "Кулинария Лента"),
        (("игрушк", "конструктор", "детск"), "Детские товары"),
        (("бытов", "стирк", "чист", "моющ", "салфетк"), "Бытовая химия"),
        (("шампун", "зубн", "мыло", "космет", "крем", "гель для", "дез"),
         "Красота и гигиена"),
        (("авто", "моторн", "омывател"), "Автотовары"),
        (("посуд", "тарелк", "кружк", "кастрюл", "салатник", "сковород"), "Посуда"),
    ]
    for words, cat in rules:
        if any(w in n for w in words):
            return cat
    return None


def classify(chain: list[dict], name: str) -> str | None:
    root, names = main_chain(chain)
    joined = " ".join(names)
    full = joined + " " + (name or "").lower()

    def has(*ws: str) -> bool:
        return any(w in full for w in ws)

    if root == "сыры":
        return "Сыры"
    if root == "колбаса, сосиски":
        return "Колбасы"
    if root == "рыба, икра, морепродукты":
        return "Рыба и морепродукты"
    if root == "мясо и птица":
        return "Птица" if has("птиц", "кури", "кур", "индейк", "утк", "гус") else "Мясо"
    if root == "молочные продукты, яйцо":
        if has("яйц"):
            return "Яйцо"
        if has("масло сливочн", "сливочное масло"):
            return "Масло сливочное"
        if has("кефир", "йогурт", "кисломолоч", "айран", "ряженк"):
            return "Кефир, йогурты"
        if has("сметан", "творог", "творож"):
            return "Сметана, творог"
        return "Молоко, сливки"
    if "овощ" in root or "фрукт" in root or "ягод" in root:
        # решаем по цепочке каталога, а не по названию товара
        # («Сладкая ягода» в названии помидоров — это бренд, а не фрукт)
        if "овощ" in joined:
            return "Овощи"
        if "фрукт" in joined or "ягод" in joined:
            return "Фрукты"
        return classify_by_name(name)
    if root == "заморозка":
        return "Заморозка"
    if root == "макароны, крупы, мука":
        if has("макарон", "паст", "лапш", "спагет", "вермишел"):
            return "Макароны"
        return "Крупы"
    if root == "хлеб и выпечка":
        return "Хлеб, выпечка"
    if root == "кофе, чай, какао":
        return "Чай" if has("чай") else "Кофе, какао"
    if root == "масло, майонез, соусы, специи":
        if has("масло") and not has("сливочн"):
            return "Масла растительные"
        return "Соусы"
    if root == "алкоголь":
        if has("пиво", "сидр", "эль", "лагер"):
            return "Пиво, слабый алкоголь"
        if has("вино", "шампан", "игрист", "просекко"):
            return "Вино"
        return "Крепкий алкоголь"
    if root == "напитки":
        return "Вода, соки, напитки"
    if root == "готовая еда":
        return "Кулинария Лента"
    if root == "сладости":
        return "Сладости"
    if root == "консервация":
        return "Консервы"
    if root == "снеки":
        return "Снэки, орехи, сухофрукты"
    if root == "бытовая химия":
        return "Бытовая химия"
    if root == "уход, гигиена":
        return "Красота и гигиена"
    if root == "товары для животных":
        return "Зоотовары"
    if root == "товары для детей":
        return "Детские товары"
    if root == "автотовары":
        return "Автотовары"
    if root == "кухня":
        return "Посуда"
    return classify_by_name(name)


# ---------------------------------------------------------------- выгода
def base_title(t: str) -> str:
    parts = (t or "").split(" ", 1)
    if parts and parts[0].endswith("%") and len(parts) > 1:
        return parts[1]
    return t or ""


BRANDS = [
    (("whiskas", "вискас"), ["whiskas", "вискас"]),
    (("hochland", "хохланд"), ["hochland", "хохланд"]),
    (("дав", "dove"), ["dove", "дав "]),
]


def brand_words(title: str) -> list[str] | None:
    t = title.lower()
    for keys, words in BRANDS:
        if any(k in t for k in keys):
            return words
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Рекомендатор категорий кешбэка Ленты")
    ap.add_argument(
        "--level", type=int, default=None,
        help="уровень лояльности = сколько категорий получают кешбэк (1..5)",
    )
    ap.add_argument(
        "--months", type=int, default=12,
        help="окно для режима window (по умолчанию 12)",
    )
    ap.add_argument(
        "--model", choices=["auto", "window"], default="auto",
        help="auto — прогноз по всей истории (по умолчанию); window — среднее за --months",
    )
    ap.add_argument(
        "--target", choices=["current", "next"], default="current",
        help="текущий месяц (факт + прогноз остатка) или следующий",
    )
    ap.add_argument(
        "--no-enrich", action="store_true",
        help="не догружать категории товаров из каталога (быстрее)",
    )
    args = ap.parse_args()

    pc = load_pc()
    if not args.no_enrich:
        fetch_missing(pc)

    cats = D["categories"]
    available = cats.get("availableCategories") or []
    previous = [base_title(x["title"]) for x in (cats.get("previousCategories") or []) if x.get("title")]

    all_dates = [
        date.fromisoformat(o["DeliveryDate"])
        for o in D["orders"]
        if o.get("DeliveryDate")
    ]
    if not all_dates:
        raise SystemExit("Нет данных: сначала соберите заказы/чеки (вкладки «Данные»/«Почта»).")
    end = max(all_dates)
    start = end - timedelta(days=30 * args.months)
    orders = [
        o for o in D["orders"]
        if o.get("DeliveryDate") and date.fromisoformat(o["DeliveryDate"]) >= start
    ]
    months = max((end - start).days / 30.44, 1.0)

    # траты по категориям и брендам в окне (для window и брендовых офферов)
    cat_spend: dict[str, float] = defaultdict(float)
    brand_spend: dict[str, float] = defaultdict(float)
    unknown: dict[str, float] = defaultdict(float)
    classified = 0.0
    total = 0.0
    for o in orders:
        for it in (o.get("_items") or []):
            val = it.get("PositionValue")
            if val is None:
                val = (it.get("Price") or 0) * (it.get("Quantity") or 1)
            val = float(val or 0)
            total += val
            name = it.get("Name") or ""
            cat = classify(pc.get(str(it.get("Id")), []), name)
            if cat:
                cat_spend[cat] += val
                classified += val
            else:
                unknown[name] += val
            nm = name.lower()
            for _, words in BRANDS:
                if any(w in nm for w in words):
                    brand_spend[words[0]] += val
    coverage = (classified / total * 100) if total else 0.0
    top_unknown = sorted(unknown.items(), key=lambda kv: -kv[1])[:10]

    # --- прогноз: авто-модель по всей истории или среднее за окно ---
    fc = None
    today = date.today()
    if args.target == "next":
        target_year, target_month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    else:
        target_year, target_month = today.year, today.month

    if args.model == "auto":
        fc = F.nowcast_current_month() if args.target == "current" else F.forecast_all(target_month)
        monthly_by_cat = fc["cat_forecast"]
        monthly_total = fc["total_forecast"]
        probs = fc["level_probs"]
        print(f"\nМодель: {fc['model']}  (MAE {fc['mae']:,.0f} ₽, MAPE {fc['mape']:.1f}%)")
        if args.target == "current":
            rem = fc["full_total"] * fc["remaining_frac"]
            print(f"Текущий месяц {target_month:02d}.{target_year}: "
                  f"факт {fc['actual_total']:,.0f} ₽ + прогноз остатка {rem:,.0f} ₽ "
                  f"(день {fc['day']}/{fc['days_in_month']})")
            print(f"Ожидаемый итог месяца: ~{monthly_total:,.0f} ₽")
        else:
            print(f"Следующий месяц {target_month:02d}.{target_year}: прогноз ~{monthly_total:,.0f} ₽")
        print("Вероятности уровней: " + ", ".join(
            f"{k} — {v * 100:.0f}%" for k, v in sorted(probs.items())
        ) + "\n")
    else:
        monthly_by_cat = {c: v / months for c, v in cat_spend.items()}
        monthly_total = total / months
        probs = {}
        print(f"\nПериод: {start} … {end}  ({months:.1f} мес.)")
        print(f"Всего трат: {total:,.0f} ₽   →  ~{monthly_total:,.0f} ₽/мес\n")

    print(f"Размечено по категориям: {coverage:.0f}% трат "
          f"(без категории {total - classified:,.0f} ₽)\n")

    rows = []
    for c in available:
        title = c.get("title") or ""
        rate = c.get("loyaltyCashback") or 0
        bt = base_title(title)
        if rate >= 30 and brand_words(title):
            words = brand_words(title) or []
            spend = sum(v for w in words for k, v in brand_spend.items() if k == w)
            monthly = spend / months
        else:
            monthly = monthly_by_cat.get(bt, 0.0)
        value = rate / 100 * monthly
        rows.append({
            "title": title, "base": bt, "rate": rate,
            "spend": monthly * months, "monthly": monthly, "value": value,
            "is_brand": brand_words(title) is not None and rate >= 30,
        })

    rows.sort(key=lambda r: r["value"], reverse=True)

    # --- уровень к концу месяца (баллы ретроактивны) ---
    ach = D.get("achievements") or {}
    dist: dict[int, int] = {}
    if args.model == "auto" and probs:
        level = args.level or max(probs, key=probs.get)
    else:
        month_tot: dict[str, float] = defaultdict(float)
        for o in orders:
            if o.get("DeliveryDate"):
                d = date.fromisoformat(o["DeliveryDate"])
                month_tot[f"{d.year}-{d.month:02d}"] += float(o.get("PaySum") or 0)
        partial_mk: set[str] = set()
        if start.day > 1:
            partial_mk.add(f"{start.year}-{start.month:02d}")
        if end.day < monthrange(end.year, end.month)[1]:
            partial_mk.add(f"{end.year}-{end.month:02d}")
        lvls = [month_level(t) for mk, t in month_tot.items() if mk not in partial_mk]
        dist = Counter(lvls)
        if not probs and dist:
            n = sum(dist.values())
            probs = {L: cnt / n for L, cnt in dist.items()}
        level = args.level or (dist.most_common(1)[0][0] if dist else 5)
        if dist:
            print("Уровни по месяцам: " + ", ".join(
                f"{k} ур. — {v} мес." for k, v in sorted(dist.items())
            ))
    level = max(1, min(int(level), len(rows), 5))

    if ach.get("currentMonthLoyaltyLevel"):
        print(f"Текущий уровень (API): {min(5, int(ach['currentMonthLoyaltyLevel']))}")
    print(f"Ожидаемый уровень к концу месяца: {level}")

    print(f"\n=== Категории по ожидаемой выгоде (₽/мес) — уровень {level} ===")
    for i, r in enumerate(rows[:15], 1):
        mark = "  [бренд]" if r["is_brand"] else ""
        cut = "   ← граница уровня" if i == level else ""
        print(f"  {i:2}. {r['value']:7.1f}  {r['rate']:>2}%  траты ~{r['monthly']:7.0f}/мес  {r['title']}{mark}{cut}")

    top = rows[:level]
    print(f"\n=== Рекомендация: первые {level} категорий (уровень {level}) ===")
    tot_value = 0
    for r in top:
        print(f"  • {r['title']}  → ~{r['value']:.0f} ₽/мес")
        tot_value += r["value"]
    print(f"\nИтого при уровне {level}: ~{tot_value:,.0f} ₽/мес")

    exp = tot_value
    if probs:
        exp = sum(probs.get(L, 0.0) * sum(r["value"] for r in rows[:L]) for L in range(1, 6))
        print(f"С учётом вероятностей уровней: ~{exp:,.0f} ₽/мес")

    if len(rows) > level and level < 5:
        print("\nСледующие по выгоде (если уровень будет выше):")
        for r in rows[level:level + 3]:
            print(f"  + {r['title']}  → ~{r['value']:.0f} ₽/мес")

    prev_value = None
    gain = None
    if previous:
        prev_vals = []
        for p in previous:
            for r in rows:
                if r["base"] == p:
                    prev_vals.append(r["value"])
                    break
        prev_value = sum(sorted(prev_vals, reverse=True)[:level])
        gain = tot_value - prev_value
        print(f"\nПрошлый выбор ({', '.join(previous)}), лучшие {level} из них: ~{prev_value:,.0f} ₽/мес")
        print(f"Прирост: ~{gain:+,.0f} ₽/мес")

    summary = {
        "generated": date.today().isoformat(),
        "model": args.model,
        "target": args.target,
        "target_month": target_month,
        "target_year": target_year,
        "forecast_mode": fc.get("mode") if fc else args.model,
        "actual_total": round(fc.get("actual_total", 0), 2) if fc else None,
        "remaining_forecast": round(fc["full_total"] * fc["remaining_frac"], 2)
        if fc and args.target == "current" else None,
        "day": fc.get("day") if fc else None,
        "days_in_month": fc.get("days_in_month") if fc else None,
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "months": round(months, 2),
        "total_spend": round(total, 2),
        "monthly_spend": round(monthly_total, 2),
        "forecast_total": round(monthly_total, 2),
        "mae": round(fc["mae"], 0) if fc else None,
        "mape": round(fc["mape"], 1) if fc else None,
        "history_months": len(fc["months"]) if fc else None,
        "coverage": {
            "pct": round(coverage, 1),
            "unclassified": round(total - classified, 2),
            "top_unknown": [{"name": n, "sum": round(v, 0)} for n, v in top_unknown],
        },
        "level": level,
        "current_level": min(5, int(ach["currentMonthLoyaltyLevel"]))
        if ach.get("currentMonthLoyaltyLevel") else None,
        "level_distribution": {str(k): v for k, v in sorted(dist.items())},
        "level_probs": {str(k): round(v, 3) for k, v in sorted(probs.items())},
        "expected_value": round(exp, 2),
        "max_value": round(tot_value, 2),
        "top_value": round(tot_value, 2),
        "recommended": [
            {"title": r["title"], "rate": r["rate"], "monthly": round(r["monthly"], 0),
             "value": round(r["value"], 1)}
            for r in top
        ],
        "next": [] if level >= 5 else [
            {"title": r["title"], "value": round(r["value"], 1)}
            for r in rows[level:level + 3]
        ],
        "all": [
            {"title": r["title"], "rate": r["rate"], "monthly": round(r["monthly"], 0),
             "value": round(r["value"], 1)}
            for r in rows[:15]
        ],
        "previous": previous,
        "previous_value": None if prev_value is None else round(prev_value, 2),
        "gain": None if gain is None else round(gain, 2),
    }
    (DATA / "recommendation.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
