#!/usr/bin/env python3
"""
Графический отчёт по покупкам в Ленте → report.html (самодостаточный файл).

Данные берёт из data/data.json (собирается collect.py), категории — из
data/product_categories.json. Картинки встраиваются в HTML (base64),
интернет для просмотра не нужен.

Запуск:
    ./.venv/bin/python report.py
"""
from __future__ import annotations

import argparse
import base64
import io
import json
from calendar import monthrange
from html import escape
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import recommend as R  # noqa: E402
from config import REPORT  # noqa: E402
from families import family  # noqa: E402

plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.25
plt.rcParams["axes.edgecolor"] = "#cccccc"
ACCENT = "#003c96"

MONTH_RU = {
    1: "янв", 2: "фев", 3: "мар", 4: "апр", 5: "май", 6: "июн",
    7: "июл", 8: "авг", 9: "сен", 10: "окт", 11: "ноя", 12: "дек",
}
DOW_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def fig_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=120, facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def order_date(o: dict) -> date | None:
    ds = o.get("DeliveryDate") or (o.get("DeliveryDateTime") or "")[:10]
    try:
        return date.fromisoformat(ds[:10])
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Отчёт за период")
    ap.add_argument("--months", type=int, default=0, help="0 = вся история")
    ap.add_argument("--start", default=None, help="YYYY-MM-DD")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD")
    args = ap.parse_args()

    pc = R.load_pc()
    orders = R.D["orders"]
    if not orders:
        raise SystemExit("Нет данных: сначала соберите заказы/чеки (вкладки «Данные»).")

    if args.start or args.end:
        s = date.fromisoformat(args.start) if args.start else None
        e = date.fromisoformat(args.end) if args.end else None
        orders = [
            o for o in orders
            if (d := order_date(o)) and (not s or d >= s) and (not e or d <= e)
        ]
    elif args.months and args.months > 0:
        dates = [d for o in orders if (d := order_date(o))]
        if dates:
            start = max(dates) - timedelta(days=30 * args.months)
            orders = [o for o in orders if (d := order_date(o)) and d >= start]
    if not orders:
        raise SystemExit("Нет данных за выбранный период.")

    dates = [d for o in orders if (d := order_date(o))]
    period_start, period_end = min(dates), max(dates)

    months: dict[str, float] = defaultdict(float)
    month_orders: dict[str, int] = defaultdict(int)
    cat_month: dict[tuple[str, str], float] = defaultdict(float)
    cat_total: dict[str, float] = defaultdict(float)
    prod_total: dict[str, float] = defaultdict(float)
    prod_count: dict[str, int] = defaultdict(int)
    fam_total: dict[str, float] = defaultdict(float)
    fam_count: dict[str, int] = defaultdict(int)
    dow: dict[int, float] = defaultdict(float)
    daily: dict[date, float] = defaultdict(float)

    total = 0.0
    for o in orders:
        d = order_date(o)
        if not d:
            continue
        mk = f"{d.year}-{d.month:02d}"
        pay = float(o.get("PaySum") or 0)
        total += pay
        months[mk] += pay
        month_orders[mk] += 1
        dow[d.weekday()] += pay
        daily[d] += pay
        for it in (o.get("_items") or []):
            v = float(it.get("PositionValue") or (it.get("Price") or 0) * (it.get("Quantity") or 1) or 0)
            cat = R.classify(pc.get(str(it.get("Id")), []), it.get("Name") or "") or "Прочее"
            cat_month[(mk, cat)] += v
            cat_total[cat] += v
            nm = (it.get("Name") or "—")[:60]
            prod_total[nm] += v
            prod_count[nm] += 1
            fam = family(it.get("Name") or "")
            fam_total[fam] += v
            fam_count[fam] += 1

    mkeys = sorted(months)
    mlabels = [f"{MONTH_RU[int(k.split('-')[1])]} {k.split('-')[0][2:]}" for k in mkeys]
    nmonths = len(mkeys)

    full_mkeys = [
        mk for mk in mkeys
        if not (
            (mk == mkeys[0] and period_start.day > 1)
            or (mk == mkeys[-1] and period_end.day < monthrange(int(mk[:4]), int(mk[5:7]))[1])
        )
    ]

    # ---- 1. Траты и число заказов по месяцам ----
    fig, ax = plt.subplots(figsize=(9, 4.2))
    vals = [months[k] for k in mkeys]
    xs = np.arange(len(mkeys))
    ax.bar(xs, vals, color=ACCENT, alpha=0.85)
    ax.set_title("Траты по месяцам, ₽")
    ax.set_ylabel("₽")
    step = 1 if len(mlabels) <= 14 else 2
    ax.set_xticks(xs[::step], [mlabels[i] for i in range(0, len(mlabels), step)],
                  rotation=45, ha="right", fontsize=8)
    if len(mlabels) <= 14:
        for x, v in zip(xs, vals):
            ax.text(x, v, f"{v:,.0f}", ha="center", va="bottom", fontsize=8)
    ax2 = ax.twinx()
    ax2.plot(xs, [month_orders[k] for k in mkeys], color="#e07b00", marker="o", lw=1.5)
    ax2.set_ylabel("заказов", color="#e07b00")
    ax2.tick_params(axis="y", colors="#e07b00")
    ax2.grid(False)
    c1 = fig_b64(fig)

    # ---- 2. Топ категорий ----
    top_cats = sorted(cat_total.items(), key=lambda kv: -kv[1])[:12]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    names = [n for n, _ in top_cats][::-1]
    vv = [v for _, v in top_cats][::-1]
    ax.barh(names, vv, color="#2e7d32")
    ax.set_title("Топ-12 категорий по тратам, ₽")
    for y, v in enumerate(vv):
        ax.text(v, y, f" {v:,.0f}", va="center", fontsize=9)
    c2 = fig_b64(fig)

    # ---- 2b. Топ товарных групп ----
    top_fams = sorted(fam_total.items(), key=lambda kv: -kv[1])[:15]
    fig, ax = plt.subplots(figsize=(9, 4.8))
    fnames = [n for n, _ in top_fams][::-1]
    fvals = [v for _, v in top_fams][::-1]
    ax.barh(fnames, fvals, color="#00695c")
    ax.set_title("Топ-15 товарных групп по тратам, ₽")
    for y, v in enumerate(fvals):
        ax.text(v, y, f" {v:,.0f}", va="center", fontsize=9)
    c9 = fig_b64(fig)

    # ---- 3. Доли категорий (donut) ----
    top8 = sorted(cat_total.items(), key=lambda kv: -kv[1])[:8]
    other = sum(cat_total.values()) - sum(v for _, v in top8)
    labels = [n for n, _ in top8] + (["Прочее"] if other > 0 else [])
    sizes = [v for _, v in top8] + ([other] if other > 0 else [])
    fig, ax = plt.subplots(figsize=(6.4, 5))
    ax.pie(sizes, labels=labels, autopct=lambda p: f"{p:.0f}%", startangle=90,
           pctdistance=0.8, textprops={"fontsize": 8})
    ax.set_title("Структура трат")
    c3 = fig_b64(fig)

    # ---- 4. Топ товаров ----
    top_prod = sorted(prod_total.items(), key=lambda kv: -kv[1])[:12]
    fig, ax = plt.subplots(figsize=(9, 4.8))
    pnames = [n[:40] for n, _ in top_prod][::-1]
    pvals = [v for _, v in top_prod][::-1]
    ax.barh(pnames, pvals, color="#8e24aa")
    ax.set_title("Топ-12 товаров по тратам, ₽")
    for y, v in enumerate(pvals):
        ax.text(v, y, f" {v:,.0f}", va="center", fontsize=8)
    c4 = fig_b64(fig)

    # ---- 5. Дни недели ----
    fig, ax = plt.subplots(figsize=(7, 3.6))
    dv = [dow.get(i, 0) for i in range(7)]
    ax.bar(DOW_RU, dv, color="#00838f")
    ax.set_title("Траты по дням недели, ₽")
    for x, v in zip(DOW_RU, dv):
        ax.text(x, v, f"{v:,.0f}", ha="center", va="bottom", fontsize=8)
    c5 = fig_b64(fig)

    # ---- 7. Теплокарта 12×12: категории × календарные месяцы ----
    heat_cats = [n for n, _ in sorted(cat_total.items(), key=lambda kv: -kv[1])[:12]]
    cal_sum: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    cal_cnt: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for mk in full_mkeys:
        m = int(mk.split("-")[1])
        for c in heat_cats:
            cal_sum[m][c] += cat_month.get((mk, c), 0.0)
            cal_cnt[m][c] += 1
    mat = np.array(
        [[cal_sum[m][c] / max(cal_cnt[m][c], 1) for m in range(1, 13)] for c in heat_cats]
    ) / 1000.0
    fig, ax = plt.subplots(figsize=(10, 0.5 * len(heat_cats) + 2))
    im = ax.imshow(mat, aspect="auto", cmap="YlGnBu")
    ax.set_xticks(range(12), [MONTH_RU[m] for m in range(1, 13)])
    ax.set_yticks(range(len(heat_cats)), heat_cats)
    ax.set_title("Средние траты по категориям и месяцам (12×12), тыс. ₽")
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            if mat[i, j] >= 0.05:
                ax.text(j, i, f"{mat[i, j]:.1f}", ha="center", va="center", fontsize=7,
                        color="white" if mat[i, j] > mat.max() * 0.6 else "#333")
    fig.colorbar(im, ax=ax, shrink=0.8)
    c7 = fig_b64(fig)

    # ---- 8. Годовая сезонность (нужно ≥2 лет истории) ----
    years = {k[:4] for k in mkeys}
    season_c8 = None
    if len(years) >= 2:
        by_cal: dict[int, list[float]] = defaultdict(list)
        for mk in full_mkeys:
            by_cal[int(mk.split("-")[1])].append(months[mk])
        cal = [sum(by_cal.get(m, [])) / len(by_cal.get(m, [])) if by_cal.get(m) else 0
               for m in range(1, 13)]
        overall = sum(months[mk] for mk in full_mkeys) / max(len(full_mkeys), 1)
        fig, ax = plt.subplots(figsize=(9, 3.8))
        ax.bar([MONTH_RU[m] for m in range(1, 13)], cal, color="#c62828", alpha=0.85)
        ax.axhline(overall, color="#333", ls="--", lw=1)
        ax.set_title("Средние траты по календарным месяцам (годовая сезонность), ₽")
        for x, v in zip(range(12), cal):
            if v:
                ax.text(x, v, f"{v:,.0f}", ha="center", va="bottom", fontsize=8)
        season_c8 = fig_b64(fig)

    # ---- 9. Баллы: факт vs система vs максимум ----
    bonus_stats: dict = {}
    _bp = R.DATA / "bonus_stats.json"
    if _bp.exists():
        try:
            bonus_stats = json.loads(_bp.read_text(encoding="utf-8"))
        except Exception:
            bonus_stats = {}
    bonus_rows = bonus_stats.get("rows") or []
    if bonus_rows:
        lo = period_start.isoformat()[:7]
        hi = period_end.isoformat()[:7]
        bonus_rows = [r for r in bonus_rows if lo <= r["month"] <= hi]
    c10 = None
    if bonus_rows:
        bm = [r["month"] for r in bonus_rows][-24:]
        idx = {r["month"]: r for r in bonus_rows}
        bl = [f"{MONTH_RU[int(m.split('-')[1])]} {m.split('-')[0][2:]}" for m in bm]
        act = [idx[m].get("actual_category", idx[m]["actual"]) for m in bm]
        promo = [idx[m].get("actual_promo", 0) for m in bm]
        exp = [idx[m].get("expected") if idx[m].get("expected") is not None else np.nan for m in bm]
        mx = [idx[m]["max_topn"] for m in bm]
        ma = [idx[m]["max_all"] for m in bm]
        xb = np.arange(len(bm))
        fig, ax = plt.subplots(figsize=(11, 4.4))
        ax.bar(xb, act, color="#2e7d32", alpha=0.85, label="факт (категории)")
        ax.bar(xb, promo, bottom=act, color="#e07b00", alpha=0.75, label="промо")
        ax.plot(xb, exp, color="#2e7d32", ls="--", lw=1.5, label="ожидаемо (система)")
        ax.plot(xb, mx, color="#003c96", marker="o", lw=2, label="макс (оптимальные N)")
        ax.plot(xb, ma, color="#c62828", ls="--", lw=1, alpha=0.35, label="потолок (все траты)")
        step = 1 if len(bl) <= 12 else 2
        ax.set_xticks(xb[::step], [bl[i] for i in range(0, len(bl), step)],
                      rotation=45, ha="right", fontsize=8)
        ax.set_title("Баллы: факт vs система vs максимум, ₽/мес")
        ax.legend()
        c10 = fig_b64(fig)

    # ---- сводка ----
    months_equiv = max((period_end - period_start).days / 30.44, 1.0)
    avg_month = total / months_equiv
    avg_check = total / len(orders) if orders else 0
    top_cat_name = top_cats[0][0] if top_cats else "—"
    top_prod_name = top_prod[0][0] if top_prod else "—"

    def card(title: str, value: str, small: bool = False) -> str:
        cls = "kpi-value small" if small else "kpi-value"
        return f"<div class='card-kpi'><div class='kpi-title'>{title}</div><div class='{cls}'>{value}</div></div>"

    def panel(title: str, b64: str) -> str:
        return f"<section class='panel'><h2>{title}</h2><img src='data:image/png;base64,{b64}'></section>"

    season_panel = panel("Годовая сезонность", season_c8) if season_c8 else ""
    if c10:
        _s = {
            "actual_category": sum(r.get("actual_category", 0) for r in bonus_rows),
            "actual_promo": sum(r.get("actual_promo", 0) for r in bonus_rows),
            "expected": sum(r.get("expected") or 0 for r in bonus_rows),
            "max_topn": sum(r.get("max_topn", 0) for r in bonus_rows),
        }
        bonus_panel = (
            "<section class='panel'><h2>Баллы: факт vs система vs максимум</h2>"
            f"<img src='data:image/png;base64,{c10}'>"
            "<p class='hint'>"
            f"Факт: категории {_s.get('actual_category', 0):,.0f} + промо {_s.get('actual_promo', 0):,.0f} · "
            f"ожидаемо {_s.get('expected', 0):,.0f} · макс (топ-N) {_s.get('max_topn', 0):,.0f}. "
            "Максимум — 5% от лучших N категорий (N = уровень)."
            "</p></section>"
        )
    else:
        bonus_panel = (
            "<div class='note'>История начислений баллов не собрана: открой в Safari "
            "«История начислений», пересними HAR и запусти collect.py.</div>"
        )

    table_rows = "".join(
        f"<tr><td>{n}</td><td class='num'>{v:,.0f} ₽</td><td class='num'>{prod_count[n]}</td></tr>"
        for n, v in top_prod
    )

    fam_rows = "".join(
        f"<tr><td>{n}</td><td class='num'>{v:,.0f} ₽</td><td class='num'>{fam_count[n]}</td></tr>"
        for n, v in sorted(fam_total.items(), key=lambda kv: -kv[1])[:25]
    )

    # все товары — для поиска по подстроке (разные фасовки/артикулы)
    all_rows = "".join(
        f"<tr data-name='{escape((n or '').lower())}' data-sum='{v:.2f}'>"
        f"<td>{escape(n or '')}</td><td class='num'>{v:,.0f} ₽</td>"
        f"<td class='num'>{prod_count[n]}</td></tr>"
        for n, v in sorted(prod_total.items(), key=lambda kv: -kv[1])
    )

    css = """
    * { box-sizing: border-box; }
    body { margin: 0; font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
           background: #f4f6f9; color: #1c2430; }
    header { background: #003c96; color: #fff; padding: 22px 28px; }
    header h1 { margin: 0 0 4px; font-size: 22px; }
    header p { margin: 0; opacity: .85; font-size: 14px; }
    .wrap { max-width: 1180px; margin: 0 auto; padding: 20px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 12px; margin-bottom: 8px; }
    .card-kpi { background: #fff; border-radius: 12px; padding: 14px 16px;
                box-shadow: 0 1px 3px rgba(0,0,0,.08); }
    .kpi-title { font-size: 12px; color: #6b7685; margin-bottom: 6px; }
    .kpi-value { font-size: 20px; font-weight: 650; color: #003c96; }
    .kpi-value.small { font-size: 15px; line-height: 1.3; overflow-wrap: anywhere; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 16px; }
    .panel { background: #fff; border-radius: 12px; padding: 14px 16px;
             box-shadow: 0 1px 3px rgba(0,0,0,.08); }
    .panel h2 { font-size: 15px; margin: 0 0 10px; color: #1c2430; }
    .panel img { width: 100%; height: auto; display: block; }
    .full { grid-column: 1 / -1; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { padding: 6px 8px; border-bottom: 1px solid #eef0f3; text-align: left; }
    th { color: #6b7685; font-weight: 600; }
    td.num, th.num { text-align: right; white-space: nowrap; }
    .note { background: #fff8e1; border-left: 4px solid #f0b400; padding: 10px 14px;
            border-radius: 8px; margin-top: 16px; font-size: 13px; color: #5a4a00; }
    .search { width: 100%; max-width: 460px; padding: 9px 12px; border: 1px solid #ccd2da;
              border-radius: 8px; font-size: 14px; margin-bottom: 8px; }
    .search-sum { font-size: 13px; color: #003c96; font-weight: 600; margin-bottom: 8px; }
    .scroll { max-height: 430px; overflow: auto; }
    .hint { color: #6b7685; font-size: 12px; margin: 8px 0 0; }
    @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
    """

    html = [
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Лента — статистика покупок</title><style>{css}</style></head><body>",
        f"<header><h1>Статистика покупок в Ленте</h1><p>{period_start} … "
        f"{period_end} · ~{months_equiv:.1f} мес · {len(orders)} заказов</p></header>",
        "<div class='wrap'>",
        "<div class='kpis'>",
        card("Всего потрачено", f"{total:,.0f} ₽"),
        card("В среднем в месяц", f"{avg_month:,.0f} ₽"),
        card("Средний чек", f"{avg_check:,.0f} ₽"),
        card("Топ-категория", top_cat_name, small=True),
        card("Топ-товар", top_prod_name[:22] + ("…" if len(top_prod_name) > 22 else ""), small=True),
        "</div>",
        "<div class='grid'>",
        panel("Траты и заказы по месяцам", c1),
        panel("Структура трат по категориям", c3),
        "<div class='full'>" + panel("Топ-12 категорий по тратам", c2) + "</div>",
        "<div class='full'>" + panel("Топ-15 товарных групп", c9) + "</div>",
        panel("Траты по дням недели", c5),
        "<div class='full'>" + panel("Категории × месяцы (12×12)", c7) + "</div>",
        season_panel,
        "<div class='full'>" + panel("Топ-12 товаров по тратам", c4) + "</div>",
        "<div class='full'>" + bonus_panel + "</div>",
        "</div>",
        "<section class='panel' style='margin-top:16px'><h2>Топ товаров</h2>"
        "<table><tr><th>Товар</th><th class='num'>Сумма</th><th class='num'>Раз</th></tr>"
        f"{table_rows}</table>"
        "<p class='hint'>Одинаковые товары в разных фасовках/артикулах — отдельные строки. "
        "Сумму по всем вариантам смотрите в поиске ниже.</p></section>",
        "<section class='panel' style='margin-top:16px'><h2>Товарные группы</h2>"
        "<table><tr><th>Группа</th><th class='num'>Сумма</th><th class='num'>Раз</th></tr>"
        f"{fam_rows}</table>"
        "<p class='hint'>Группа = первое существительное названия (лемма) с нормализацией "
        "сокращений: «Молодая кукуруза» → «кукуруза», «шок» → «шоколад», «нап» → «напиток».</p>"
        "</section>",
        "<section class='panel' style='margin-top:16px'><h2>Поиск по всем товарам</h2>"
        "<input id='q' class='search' placeholder='авокадо, president, геркулес, kinder…'>"
        "<div id='sum' class='search-sum'></div>"
        "<div class='scroll'><table id='ptable'><thead><tr><th>Товар</th>"
        "<th class='num'>Сумма</th><th class='num'>Раз</th></tr></thead>"
        f"<tbody>{all_rows}</tbody></table></div>"
        "<p class='hint'>Сумма считается по всем названиям, содержащим запрос — "
        "включая разные фасовки и артикулы.</p></section>",
        "<script>(function(){const q=document.getElementById('q');if(!q)return;"
        "const rows=Array.from(document.querySelectorAll('#ptable tbody tr'));"
        "const out=document.getElementById('sum');"
        "function upd(){const s=q.value.trim().toLowerCase();let total=0,n=0;"
        "for(const r of rows){const show=!s||r.dataset.name.includes(s);"
        "r.style.display=show?'':'none';if(show){total+=parseFloat(r.dataset.sum||'0');n++;}}"
        "out.textContent=(s?'Найдено: ':'Всего: ')+n.toLocaleString('ru-RU')+' поз., '+"
        "total.toLocaleString('ru-RU')+' ₽';}"
        "q.addEventListener('input',upd);upd();})();</script>",
        "<div class='note'>" + (
            f"История: {nmonths} мес ({period_start} … {period_end}), "
            f"годовая сезонность по {len(years)} годам. Неполные крайние месяцы на графике "
            "сезонности исключены."
            if len(years) >= 2 else
            f"История: {nmonths} мес. Для годовой сезонности нужно ≥2 лет — добавь ещё чеков."
        ) + "</div>",
        "</div></body></html>",
    ]

    out = REPORT
    out.write_text("".join(html), encoding="utf-8")
    print(f"Готово: {out}")
    print(f"  месяцев: {nmonths}, заказов: {len(orders)}, категорий: {len(cat_total)}, товаров: {len(prod_total)}")


if __name__ == "__main__":
    main()
