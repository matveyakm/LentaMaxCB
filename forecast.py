#!/usr/bin/env python3
"""
Прогноз месячных трат по категориям с авто-выбором модели по бэктесту.

Кандидаты: средние за 3/4/6/9/12 мес, смесь 4/6, EWMA, сезонная модель
(уровень × сезонный коэффициент со сжатием). Модель выбирается по MAE
на последних 12 месяцах твоей же истории.

Почему не нейросеть: ~26 месячных точек на одного человека — любая сеть
переобучится. Устойчивее статистика: адаптивное окно + усадка сезонности.

Запуск:
    ./.venv/bin/python forecast.py
"""
from __future__ import annotations

import calendar
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

import dataset

HALF_LIFE = 4.0
SEASON_PRIOR = 10.0
MODELS = ["last3", "last4", "last6", "last9", "last12", "blend46", "ewma2", "ewma4", "seasonal"]
LEVEL_THRESHOLDS = [2000, 5000, 10500, 15500, 25000]


# ------------------------------------------------------------------ данные
def build() -> tuple[list[str], dict[str, float], dict[str, dict[str, float]]]:
    import recommend as R

    D = dataset.load()
    pc = R.load_pc()
    totals: dict[str, float] = defaultdict(float)
    cats: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    for o in D["orders"]:
        ds = o.get("DeliveryDate")
        if not ds:
            continue
        d = date.fromisoformat(ds)
        mk = f"{d.year}-{d.month:02d}"
        totals[mk] += float(o.get("PaySum") or 0)
        for it in (o.get("_items") or []):
            v = float(it.get("PositionValue") or 0)
            cat = R.classify(pc.get(str(it.get("Id")), []), it.get("Name") or "") or "Прочее"
            cats[cat][mk] += v

    months = sorted(totals)
    if months:
        p0 = date.fromisoformat(D["period"]["start"])
        p1 = date.fromisoformat(D["period"]["end"])
        if p0.day > 1:
            months = months[1:]
        if months:
            y, m = map(int, months[-1].split("-"))
            if p1.day < calendar.monthrange(y, m)[1]:
                months = months[:-1]
    return months, totals, cats


def ewma_level(x: np.ndarray, half_life: float = HALF_LIFE) -> np.ndarray:
    if len(x) == 0:
        return x
    a = 1 - 0.5 ** (1.0 / half_life)
    out = np.empty(len(x), dtype=float)
    out[0] = x[0]
    for t in range(1, len(x)):
        out[t] = a * x[t] + (1 - a) * out[t - 1]
    return out


def seasonal_factors(
    months: list[str],
    x: np.ndarray,
    half_life: float = HALF_LIFE,
    prior: float = SEASON_PRIOR,
    overall: dict[int, float] | None = None,
) -> dict[int, float]:
    levels = ewma_level(x, half_life)
    ratios: list[tuple[int, float, int]] = []
    for t in range(1, len(x)):
        if levels[t - 1] > 0:
            ratios.append((int(months[t].split("-")[1]), x[t] / levels[t - 1], t))
    out: dict[int, float] = {}
    for m in range(1, 13):
        vals = [(r, t) for (mm, r, t) in ratios if mm == m]
        target = (overall or {}).get(m, 1.0) if overall else 1.0
        if not vals:
            out[m] = target
            continue
        num = den = 0.0
        for r, t in vals:
            w = 0.5 ** ((len(x) - 1 - t) / half_life)
            num += w * r
            den += w
        s_hat = num / den
        n = len(vals)
        out[m] = (n * s_hat + prior * target) / (n + prior)
    return out


# ------------------------------------------------------------------ модели
def predict(model: str, months: list[str], x: np.ndarray, t: int,
            target_m: int, overall_s: dict[int, float] | None = None) -> float:
    if t <= 0:
        return 0.0
    if model == "last3":
        return float(np.mean(x[max(0, t - 3):t]))
    if model == "last4":
        return float(np.mean(x[max(0, t - 4):t]))
    if model == "last9":
        return float(np.mean(x[max(0, t - 9):t]))
    if model == "last12":
        return float(np.mean(x[max(0, t - 12):t]))
    if model == "blend46":
        return 0.5 * float(np.mean(x[max(0, t - 4):t])) + 0.5 * float(np.mean(x[max(0, t - 6):t]))
    if model == "ewma2":
        return float(ewma_level(x[:t], 2)[-1])
    if model == "ewma4":
        return float(ewma_level(x[:t], 4)[-1])
    if model == "seasonal":
        lvl = float(ewma_level(x[:t], HALF_LIFE)[-1])
        s = seasonal_factors(months[:t], x[:t], HALF_LIFE, prior=SEASON_PRIOR, overall=overall_s)
        return lvl * s[target_m]
    return float(np.mean(x[max(0, t - 6):t]))


def backtest(months: list[str], x: np.ndarray, model: str,
             last: int = 12, overall_s: dict[int, float] | None = None) -> dict:
    start = max(3, len(x) - last)
    errs: list[float] = []
    ratios: list[float] = []
    rows: list[tuple[str, float, float]] = []
    for t in range(start, len(x)):
        target_m = int(months[t].split("-")[1])
        p = predict(model, months, x, t, target_m, overall_s)
        a = x[t]
        if p > 0:
            errs.append(abs(a - p))
            ratios.append(a / p)
            rows.append((months[t], a, p))
    if not errs:
        return {"mae": float("inf"), "mape": float("inf"), "ratios": [], "rows": []}
    mae = float(np.mean(errs))
    mape = float(np.mean([abs(a - p) / a for _, a, p in rows if a > 0])) * 100
    return {"mae": mae, "mape": mape, "ratios": ratios, "rows": rows}


def choose_model(months: list[str], x: np.ndarray) -> dict:
    best = None
    for m in MODELS:
        r = backtest(months, x, m)
        if best is None or r["mae"] < best["mae"]:
            best = {"model": m, **r}
    return best or {"model": "last6", "mae": 0.0, "mape": 0.0, "ratios": [], "rows": []}


# ------------------------------------------------------------------ прогноз
def forecast_all(target_month: int) -> dict:
    months, totals, cats = build()
    x = np.array([totals[m] for m in months], dtype=float)
    best = choose_model(months, x)
    model = best["model"]
    s_total = seasonal_factors(months, x, HALF_LIFE, prior=SEASON_PRIOR)
    total_fc = predict(model, months, x, len(x), target_month, s_total)

    cat_fc: dict[str, float] = {}
    for cat, per in cats.items():
        arr = np.array([per.get(m, 0.0) for m in months], dtype=float)
        if arr.sum() <= 0:
            continue
        cat_fc[cat] = predict(model, months, arr, len(x), target_month, s_total)

    probs: dict[int, float] = {}
    if best["ratios"]:
        sims = total_fc * np.array(best["ratios"])
        geq = {i: float((sims >= t).mean()) for i, t in enumerate(LEVEL_THRESHOLDS, 1)}
        # превращаем P(уровень >= N) в P(уровень = N)
        for i in range(1, 6):
            probs[i] = max(geq[i] - geq[i + 1], 0.0) if i < 5 else geq[5]
        probs[0] = max(1.0 - geq[1], 0.0)

    return {
        "target_month": target_month,
        "model": model,
        "mae": best["mae"],
        "mape": best["mape"],
        "months": months,
        "level_total": float(ewma_level(x, HALF_LIFE)[-1]),
        "season_total": s_total[target_month],
        "total_forecast": float(total_fc),
        "cat_forecast": cat_fc,
        "level_probs": probs,
        "ratios": best["ratios"],
        "history_total": x,
    }


def nowcast_current_month() -> dict:
    """Текущий месяц: факт покупок + прогноз остатка по внутримесячной кривой."""
    import recommend as R

    today = date.today()
    target_month = today.month
    months, totals, cats = build()
    full = forecast_all(target_month)

    D = dataset.load()
    pc = R.load_pc()
    cur_mk = f"{today.year}-{today.month:02d}"
    actual_total = 0.0
    actual_cat: dict[str, float] = defaultdict(float)
    month_daily: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    complete = set(months)

    for o in D["orders"]:
        ds = o.get("DeliveryDate")
        if not ds:
            continue
        d = date.fromisoformat(ds)
        mk = f"{d.year}-{d.month:02d}"
        if mk == cur_mk:
            actual_total += float(o.get("PaySum") or 0)
            for it in (o.get("_items") or []):
                v = float(it.get("PositionValue") or 0)
                cat = R.classify(pc.get(str(it.get("Id")), []), it.get("Name") or "") or "Прочее"
                actual_cat[cat] += v
        if mk in complete:
            month_daily[mk][d.day] += float(o.get("PaySum") or 0)

    avg_cum: dict[int, float] = {}
    for day in range(1, 32):
        vals = []
        for mk, days in month_daily.items():
            tot = totals.get(mk, 0.0)
            if tot <= 0:
                continue
            vals.append(sum(v for dd, v in days.items() if dd <= day) / tot)
        avg_cum[day] = sum(vals) / len(vals) if vals else 0.0

    dim = calendar.monthrange(today.year, today.month)[1]
    day = min(today.day, dim)
    cum = avg_cum.get(day, 0.0)
    remaining = max(1.0 - cum, 0.0)

    cat_now = {
        c: actual_cat.get(c, 0.0) + full["cat_forecast"].get(c, 0.0) * remaining
        for c in set(actual_cat) | set(full["cat_forecast"])
    }
    total_now = actual_total + full["total_forecast"] * remaining

    ratios = full.get("ratios") or []
    probs: dict[int, float] = {}
    if ratios:
        sims = actual_total + full["total_forecast"] * remaining * np.array(ratios)
        geq = {i: float((sims >= t).mean()) for i, t in enumerate(LEVEL_THRESHOLDS, 1)}
        for i in range(1, 6):
            probs[i] = max(geq[i] - geq[i + 1], 0.0) if i < 5 else geq[5]
        probs[0] = max(1.0 - geq[1], 0.0)
    else:
        probs[R.month_level(total_now)] = 1.0

    out = dict(full)
    out.update(
        {
            "mode": "current",
            "target_month": target_month,
            "cat_forecast": cat_now,
            "total_forecast": float(total_now),
            "level_probs": probs,
            "actual_total": float(actual_total),
            "actual_cat": dict(actual_cat),
            "remaining_frac": remaining,
            "cum_frac": cum,
            "day": day,
            "days_in_month": dim,
            "full_total": float(full["total_forecast"]),
        }
    )
    return out


if __name__ == "__main__":
    cats_meta = json.loads((dataset.DATA / "data.json").read_text()).get("categories") or {}
    target = int(cats_meta.get("month") or 12)
    f = forecast_all(target)
    print(f"Модель: {f['model']}  (MAE {f['mae']:,.0f} ₽, MAPE {f['mape']:.1f}%)")
    print(f"Прогноз на месяц {target}: ~{f['total_forecast']:,.0f} ₽")
    print("Вероятности уровней:", {k: f"{v*100:.0f}%" for k, v in f["level_probs"].items()})
    print("\nТоп категорий:")
    for name, v in sorted(f["cat_forecast"].items(), key=lambda kv: -kv[1])[:12]:
        print(f"  {name:28} ~{v:7,.0f} ₽/мес")
