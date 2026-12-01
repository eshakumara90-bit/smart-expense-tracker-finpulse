"""Data cleaning, aggregation, ML forecasting, anomaly detection, chatbot, and PDF reports."""

from __future__ import annotations

import calendar
import csv
import io
import re
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
import pandas as pd

from database import CATEGORIES, CURRENCIES, convert_currency


def fmt_curr(amount: float, currency: str = "INR", decimals: int = 2) -> str:
    sym = CURRENCIES.get(currency, CURRENCIES["INR"])["symbol"]
    return f"{sym}{amount:,.{decimals}f}"

CATEGORY_KEYWORDS: Dict[str, Dict[str, float]] = {
    "Food": {
        "food": 2.0, "lunch": 2.2, "dinner": 2.2, "breakfast": 2.2, "coffee": 2.0,
        "latte": 2.0, "starbucks": 2.5, "cafe": 1.8, "canteen": 2.4, "zomato": 2.6,
        "swiggy": 2.6, "ubereats": 2.6, "doordash": 2.6, "grocery": 2.3, "groceries": 2.3,
        "snack": 1.8, "snacks": 1.8, "chai": 2.0, "tea": 1.6, "pizza": 2.2,
        "burger": 2.2, "restaurant": 2.3, "bakery": 2.0, "meal": 1.8,
    },
    "Travel": {
        "uber": 2.6, "lyft": 2.6, "ola": 2.6, "metro": 2.5, "bus": 2.3,
        "train": 2.4, "flight": 2.6, "taxi": 2.4, "cab": 2.4, "rickshaw": 2.4,
        "commute": 2.2, "fuel": 2.3, "petrol": 2.4, "gas": 1.8, "parking": 2.0,
        "toll": 2.0, "travel": 2.2, "ticket": 1.2,
    },
    "College": {
        "college": 2.6, "tuition": 2.8, "textbook": 2.7, "book": 1.8, "books": 2.0,
        "udemy": 2.5, "coursera": 2.5, "course": 2.1, "exam": 2.5, "lab": 2.2,
        "printout": 2.3, "printouts": 2.3, "stationery": 2.4, "notebook": 2.2,
        "notebooks": 2.2, "campus": 1.8, "semester": 2.5, "library": 2.2, "certification": 2.3,
    },
    "Shopping": {
        "amazon": 2.4, "flipkart": 2.4, "mall": 2.1, "clothes": 2.4, "shirt": 2.2,
        "tee": 2.0, "shoes": 2.4, "uniqlo": 2.5, "zara": 2.5, "headphones": 2.3,
        "electronics": 2.2, "backpack": 2.2, "shopping": 2.4, "accessories": 2.0,
        "cable": 1.8, "watch": 1.9,
    },
    "Healthcare": {
        "pharmacy": 2.6, "medicine": 2.5, "meds": 2.5, "doctor": 2.6, "clinic": 2.6,
        "hospital": 2.7, "dental": 2.5, "vitamins": 2.3, "health": 2.2,
        "healthcare": 2.6, "checkup": 2.4, "medical": 2.5, "therapy": 2.4,
    },
    "Entertainment": {
        "movie": 2.5, "cinema": 2.5, "netflix": 2.6, "spotify": 2.6, "game": 2.2,
        "gaming": 2.3, "bowling": 2.4, "concert": 2.5, "party": 2.1,
        "youtube": 2.0, "entertainment": 2.4,
    },
    "Bills": {
        "wifi": 2.5, "wi-fi": 2.5, "internet": 2.4, "electricity": 2.6, "water": 2.0,
        "rent": 2.6, "mobile": 2.0, "recharge": 2.0, "data plan": 2.4, "cloud": 1.9,
        "bill": 2.4, "bills": 2.5, "phone": 1.9, "subscription": 1.8, "utility": 2.3,
    },
}


def auto_categorize(title: str, notes: str = "") -> Tuple[str, float]:
    """Predicts an expense category from title and notes using weighted token scoring."""
    text = f"{title} {notes}".lower().strip()
    if not text:
        return "Others", 0.0

    tokens = set(re.findall(r"[a-z0-9\-]+", text))
    scores: Dict[str, float] = {}
    for cat, kw_map in CATEGORY_KEYWORDS.items():
        score = 0.0
        for kw, weight in kw_map.items():
            if " " in kw:
                if kw in text:
                    score += weight
            elif kw in tokens or kw in text:
                score += weight
        if score > 0:
            scores[cat] = score

    if not scores:
        return "Others", 0.35

    best_cat = max(scores, key=lambda k: scores[k])
    total_score = sum(scores.values())
    confidence = round(min(0.99, 0.55 + 0.44 * (scores[best_cat] / max(total_score, 1e-9))), 2)
    return best_cat, confidence


def _parse_flexible_date(raw: Any) -> Optional[str]:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    parsed = pd.to_datetime(s, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date().isoformat()


def _parse_clean_amount(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw).strip())
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if not np.isfinite(val) or val <= 0:
        return None
    return round(val, 2)


def clean_and_prepare_csv(
    csv_text: str,
    existing_keys: Optional[Set[Tuple[str, str, float]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Cleans raw CSV data, normalizes columns/dates/currency, auto-categorizes, and deduplicates."""
    existing = set(existing_keys or set())
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV file is empty or missing a header row.")

    col_map: Dict[str, str] = {}
    for col in reader.fieldnames:
        norm = col.strip().lower()
        if norm in {"date", "transaction date", "txn_date", "day"}:
            col_map["date"] = col
        elif norm in {"title", "description", "merchant", "item", "expense", "name"}:
            col_map["title"] = col
        elif norm in {"category", "cat", "type", "group"}:
            col_map["category"] = col
        elif norm in {"amount", "cost", "price", "value", "spent", "debit"}:
            col_map["amount"] = col
        elif norm in {"payment_method", "payment", "method", "mode"}:
            col_map["payment_method"] = col
        elif norm in {"notes", "note", "memo", "remarks"}:
            col_map["notes"] = col

    if "title" not in col_map or "amount" not in col_map:
        raise ValueError("CSV must contain at least a Title/Description column and an Amount column.")

    total_rows = 0
    invalid_rows = 0
    duplicate_rows = 0
    auto_categorized_rows = 0
    cleaned_records: List[Dict[str, Any]] = []
    seen_in_batch: Set[Tuple[str, str, float]] = set()

    for row in reader:
        total_rows += 1
        title = str(row.get(col_map["title"], "")).strip()
        amount = _parse_clean_amount(row.get(col_map["amount"]))
        parsed_date = _parse_flexible_date(row.get(col_map["date"])) if "date" in col_map else date.today().isoformat()

        if not title or amount is None or parsed_date is None:
            invalid_rows += 1
            continue

        notes = str(row.get(col_map["notes"], "")).strip() if "notes" in col_map else ""
        payment_method = str(row.get(col_map["payment_method"], "UPI")).strip() if "payment_method" in col_map else "UPI"
        if not payment_method:
            payment_method = "UPI"

        raw_cat = str(row.get(col_map["category"], "")).strip() if "category" in col_map else ""
        matched_cat = next((c for c in CATEGORIES if c.lower() == raw_cat.lower()), None)
        was_auto = False
        if matched_cat is None:
            matched_cat, _ = auto_categorize(title, notes)
            was_auto = True

        dedup_key = (parsed_date, title.lower(), amount)
        if dedup_key in existing or dedup_key in seen_in_batch:
            duplicate_rows += 1
            continue

        if was_auto:
            auto_categorized_rows += 1

        seen_in_batch.add(dedup_key)
        cleaned_records.append(
            {
                "date": parsed_date,
                "title": title,
                "category": matched_cat,
                "amount": amount,
                "payment_method": payment_method,
                "notes": notes,
            }
        )

    report = {
        "total_rows": total_rows,
        "imported_rows": len(cleaned_records),
        "invalid_rows_dropped": invalid_rows,
        "duplicates_skipped": duplicate_rows,
        "auto_categorized_rows": auto_categorized_rows,
    }
    return cleaned_records, report


def _empty_insights(budgets: Dict[str, float], goals: List[Dict[str, Any]], display_currency: str = "INR") -> Dict[str, Any]:
    conv_budgets = {c: convert_currency(v, "INR", display_currency) for c, v in budgets.items()}
    total_budget = round(sum(conv_budgets.values()), 2)
    total_savings = round(sum(convert_currency(float(g["current_amount"]), "INR", display_currency) for g in goals), 2)
    return {
        "currency": display_currency,
        "available_months": [],
        "active_month": None,
        "kpis": {
            "total_spend": 0.0,
            "month_spend": 0.0,
            "avg_daily_spend": 0.0,
            "transaction_count": 0,
            "mom_change_pct": None,
            "total_budget": total_budget,
            "remaining_balance": total_budget,
            "total_savings": total_savings,
            "budget_used_pct": 0.0,
            "projected_month_spend": 0.0,
            "next_month_prediction": 0.0,
            "top_category": None,
        },
        "category_breakdown": [
            {
                "category": cat,
                "amount": 0.0,
                "month_amount": 0.0,
                "count": 0,
                "share_pct": 0.0,
                "budget": conv_budgets.get(cat, 0.0),
                "budget_pct": 0.0,
                "status": "ok",
            }
            for cat in CATEGORIES
        ],
        "daily_trend": [],
        "monthly_category_stacked": [],
        "weekday_pattern": [],
        "anomalies": [],
        "saving_tips": [
            {
                "title": "Start Logging Daily Expenses",
                "detail": "Add expenses via form, voice, or CSV import to unlock ML forecasts and personalized saving tips.",
                "impact": "Baseline setup",
                "severity": "info",
            }
        ],
        "notifications": [],
    }


def compute_insights(
    expenses: Iterable[Dict[str, Any]],
    budgets: Dict[str, float],
    goals: Optional[List[Dict[str, Any]]] = None,
    selected_month: Optional[str] = None,
    display_currency: str = "INR",
) -> Dict[str, Any]:
    """Computes KPIs, 5 chart datasets, ML predictions, anomalies, tips, and smart notifications."""
    curr_code = display_currency if display_currency in CURRENCIES else "INR"
    goals_list = list(goals or [])
    rows = list(expenses)
    if not rows:
        return _empty_insights(budgets, goals_list, curr_code)

    df = pd.DataFrame(rows)
    df["date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date_dt"]).copy()
    if df.empty:
        return _empty_insights(budgets, goals_list, curr_code)

    if "currency" not in df.columns:
        df["currency"] = "INR"
    df["raw_amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    df["amount"] = [
        convert_currency(amt, str(src or "INR"), curr_code)
        for amt, src in zip(df["raw_amount"], df["currency"])
    ]
    df["month"] = df["date_dt"].dt.strftime("%Y-%m")
    available_months = sorted(df["month"].unique().tolist(), reverse=True)

    conv_budgets = {c: convert_currency(float(budgets.get(c, 0.0)), "INR", curr_code) for c in CATEGORIES}
    conv_goals = [
        {
            **g,
            "current_amount": convert_currency(float(g["current_amount"]), "INR", curr_code),
            "target_amount": convert_currency(float(g["target_amount"]), "INR", curr_code),
        }
        for g in goals_list
    ]

    active_month = selected_month if (selected_month and selected_month in available_months) else available_months[0]
    if selected_month == "All":
        active_month = available_months[0]
        scoped_df = df.copy()
    else:
        scoped_df = df[df["month"] == active_month].copy()

    month_df = df[df["month"] == active_month].copy()

    total_spend = round(float(scoped_df["amount"].sum()), 2)
    month_spend = round(float(month_df["amount"].sum()), 2)
    tx_count = int(len(scoped_df))
    unique_days = max(1, int(scoped_df["date_dt"].dt.date.nunique()))
    avg_daily_spend = round(total_spend / unique_days, 2)

    mom_change_pct: Optional[float] = None
    month_idx = available_months.index(active_month)
    if month_idx + 1 < len(available_months):
        prev_month = available_months[month_idx + 1]
        prev_spend = float(df[df["month"] == prev_month]["amount"].sum())
        if prev_spend > 0:
            mom_change_pct = round(((month_spend - prev_spend) / prev_spend) * 100.0, 1)

    total_budget = round(sum(float(conv_budgets.get(c, 0.0)) for c in CATEGORIES), 2)
    remaining_balance = round(total_budget - month_spend, 2)
    budget_used_pct = round((month_spend / total_budget) * 100.0, 1) if total_budget > 0 else 0.0
    total_savings = round(sum(float(g["current_amount"]) for g in conv_goals), 2)

    # Daily trend + 7-day rolling average
    daily_series = (
        scoped_df.groupby(scoped_df["date_dt"].dt.strftime("%Y-%m-%d"))["amount"]
        .sum()
        .sort_index()
    )
    full_date_range = pd.date_range(start=daily_series.index.min(), end=daily_series.index.max(), freq="D")
    daily_reindexed = daily_series.reindex(full_date_range.strftime("%Y-%m-%d"), fill_value=0.0)
    rolling_7d = daily_reindexed.rolling(window=7, min_periods=1).mean()

    daily_trend = [
        {
            "date": dt_str,
            "amount": round(float(val), 2),
            "rolling_avg": round(float(rolling_7d.loc[dt_str]), 2),
        }
        for dt_str, val in daily_reindexed.items()
    ]

    # End-of-month linear regression forecast
    year_num, month_num = map(int, active_month.split("-"))
    days_in_month = calendar.monthrange(year_num, month_num)[1]
    m_daily = month_df.groupby(month_df["date_dt"].dt.day)["amount"].sum().sort_index()
    observed_days = int(m_daily.index.max()) if not m_daily.empty else 1
    cum_x = np.arange(1, observed_days + 1, dtype=float)
    cum_y = np.array(
        [m_daily.reindex(range(1, d + 1), fill_value=0.0).sum() for d in range(1, observed_days + 1)],
        dtype=float,
    )
    if len(cum_x) >= 3:
        slope, intercept = np.polyfit(cum_x, cum_y, 1)
        slope = max(0.0, float(slope))
        projected_eom = max(month_spend, round(float(slope * days_in_month + intercept), 2))
    else:
        projected_eom = round((month_spend / max(observed_days, 1)) * days_in_month, 2)

    # Next-month ML prediction across monthly totals
    monthly_totals = df.groupby("month")["amount"].sum().sort_index()
    if len(monthly_totals) >= 2:
        mx = np.arange(len(monthly_totals), dtype=float)
        my = monthly_totals.values.astype(float)
        m_slope, m_intercept = np.polyfit(mx, my, 1)
        next_month_prediction = max(0.0, round(float(m_slope * len(monthly_totals) + m_intercept), 2))
    else:
        next_month_prediction = projected_eom

    # Stacked Bar Chart: Monthly Category Comparison (last 6 months)
    recent_months = sorted(available_months)[:6]
    pivot = (
        df[df["month"].isin(recent_months)]
        .pivot_table(index="month", columns="category", values="amount", aggfunc="sum", fill_value=0.0)
        .sort_index()
    )
    monthly_category_stacked = []
    for m in pivot.index:
        entry: Dict[str, Any] = {"month": m}
        for cat in CATEGORIES:
            entry[cat] = round(float(pivot.loc[m, cat]), 2) if cat in pivot.columns else 0.0
        monthly_category_stacked.append(entry)

    # Category Breakdown
    cat_agg = scoped_df.groupby("category")["amount"].agg(["sum", "count"])
    month_cat_agg = month_df.groupby("category")["amount"].sum()

    category_breakdown: List[Dict[str, Any]] = []
    for cat in CATEGORIES:
        amt = round(float(cat_agg.loc[cat, "sum"]), 2) if cat in cat_agg.index else 0.0
        cnt = int(cat_agg.loc[cat, "count"]) if cat in cat_agg.index else 0
        m_amt = round(float(month_cat_agg.get(cat, 0.0)), 2)
        b_limit = round(float(conv_budgets.get(cat, 0.0)), 2)
        b_pct = round((m_amt / b_limit) * 100.0, 1) if b_limit > 0 else 0.0
        status = "over" if b_pct >= 100 else ("warn" if b_pct >= 80 else "ok")
        share_pct = round((amt / total_spend) * 100.0, 1) if total_spend > 0 else 0.0
        category_breakdown.append(
            {
                "category": cat,
                "amount": amt,
                "month_amount": m_amt,
                "count": cnt,
                "share_pct": share_pct,
                "budget": b_limit,
                "budget_pct": b_pct,
                "status": status,
            }
        )
    category_breakdown.sort(key=lambda x: x["amount"], reverse=True)
    top_category = category_breakdown[0]["category"] if category_breakdown and category_breakdown[0]["amount"] > 0 else None

    # Day of Week Pattern
    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    scoped_df["dow"] = scoped_df["date_dt"].dt.dayofweek
    dow_totals = scoped_df.groupby("dow")["amount"].sum()
    dow_counts = scoped_df.groupby("dow")["date_dt"].nunique()
    weekday_pattern = []
    for i, name in enumerate(dow_names):
        tot = float(dow_totals.get(i, 0.0))
        cnt = int(dow_counts.get(i, 0))
        weekday_pattern.append(
            {"day": name, "total": round(tot, 2), "avg": round(tot / cnt, 2) if cnt > 0 else 0.0}
        )

    # Z-Score Anomaly Detection
    anomalies: List[Dict[str, Any]] = []
    if len(df) >= 8:
        cat_stats = df.groupby("category")["amount"].agg(["mean", "std"]).fillna(0.0)
        overall_mean = float(df["amount"].mean())
        overall_std = float(df["amount"].std()) or 1.0
        for _, r in scoped_df.iterrows():
            cat = r["category"]
            c_mean = float(cat_stats.loc[cat, "mean"]) if cat in cat_stats.index else overall_mean
            c_std = float(cat_stats.loc[cat, "std"]) if cat in cat_stats.index else overall_std
            denom = c_std if c_std > 1e-6 else overall_std
            z = (float(r["amount"]) - c_mean) / max(denom, 1.0)
            if z >= 1.9 and float(r["amount"]) > c_mean * 1.6:
                anomalies.append(
                    {
                        "id": int(r["id"]),
                        "date": str(r["date"]),
                        "title": str(r["title"]),
                        "category": cat,
                        "amount": round(float(r["amount"]), 2),
                        "category_avg": round(c_mean, 2),
                        "z_score": round(z, 2),
                    }
                )
        anomalies.sort(key=lambda x: x["z_score"], reverse=True)
        anomalies = anomalies[:5]

    # AI-Driven Saving Tips
    tips: List[Dict[str, Any]] = []
    if total_budget > 0 and projected_eom > total_budget:
        overage = round(projected_eom - total_budget, 2)
        tips.append(
            {
                "title": "Projected Monthly Budget Overrun",
                "detail": f"{active_month} spend is projected at {fmt_curr(projected_eom, curr_code)} ({fmt_curr(overage, curr_code)} above your {fmt_curr(total_budget, curr_code)} budget).",
                "impact": f"Save {fmt_curr(overage, curr_code)}/mo",
                "severity": "high",
            }
        )

    if category_breakdown and category_breakdown[0]["amount"] > 0:
        top = category_breakdown[0]
        cut_15 = round(top["amount"] * 0.15, 2)
        if cut_15 > 0:
            tips.append(
                {
                    "title": f"Trim {top['category']} Spend by 15%",
                    "detail": f"{top['category']} represents {top['share_pct']}% of scoped spending ({fmt_curr(top['amount'], curr_code)}).",
                    "impact": f"Save {fmt_curr(cut_15, curr_code)}",
                    "severity": "medium",
                }
            )

    wkday_avgs = [d["avg"] for d in weekday_pattern[:5] if d["avg"] > 0]
    wkend_avgs = [d["avg"] for d in weekday_pattern[5:] if d["avg"] > 0]
    if wkday_avgs and wkend_avgs:
        wd_mean = float(np.mean(wkday_avgs))
        we_mean = float(np.mean(wkend_avgs))
        if wd_mean > 0 and we_mean > wd_mean * 1.2:
            lift_pct = round(((we_mean - wd_mean) / wd_mean) * 100.0)
            est_save = round((we_mean - wd_mean) * 4, 2)
            tips.append(
                {
                    "title": f"Weekend Spending Spike (+{lift_pct}%)",
                    "detail": f"Weekend daily average ({fmt_curr(we_mean, curr_code)}) is {lift_pct}% higher than weekdays ({fmt_curr(wd_mean, curr_code)}).",
                    "impact": f"Save ~{fmt_curr(est_save, curr_code)}/mo",
                    "severity": "medium",
                }
            )

    micro_threshold = convert_currency(200.0, "INR", curr_code)
    micro_df = month_df[month_df["amount"] <= micro_threshold]
    if len(micro_df) >= 5:
        micro_total = round(float(micro_df["amount"].sum()), 2)
        tips.append(
            {
                "title": f"{len(micro_df)} Small Purchases Under {fmt_curr(micro_threshold, curr_code, 0)}",
                "detail": f"Frequent micro-transactions totaled {fmt_curr(micro_total, curr_code)} in {active_month}.",
                "impact": f"Save ~{fmt_curr(round(micro_total * 0.3, 2), curr_code)}/mo",
                "severity": "low",
            }
        )

    if not tips:
        tips.append(
            {
                "title": "Healthy Spending Pace",
                "detail": f"Your {active_month} spending is aligned with your budgets.",
                "impact": "On track",
                "severity": "info",
            }
        )

    # Smart Notifications
    notifications: List[Dict[str, str]] = []
    for c in category_breakdown:
        if c["status"] == "over":
            notifications.append(
                {
                    "type": "budget",
                    "severity": "high",
                    "message": f"{c['category']} budget exceeded ({c['budget_pct']}% of {fmt_curr(c['budget'], curr_code, 0)}).",
                }
            )
        elif c["status"] == "warn":
            notifications.append(
                {
                    "type": "budget",
                    "severity": "warn",
                    "message": f"{c['category']} budget is at {c['budget_pct']}% ({fmt_curr(c['month_amount'], curr_code, 0)}/{fmt_curr(c['budget'], curr_code, 0)}).",
                }
            )
    if anomalies:
        top_anom = anomalies[0]
        notifications.append(
            {
                "type": "anomaly",
                "severity": "warn",
                "message": f"Unusual {top_anom['category']} spend: {top_anom['title']} ({fmt_curr(top_anom['amount'], curr_code)}).",
            }
        )
    for g in conv_goals:
        target = float(g["target_amount"])
        curr = float(g["current_amount"])
        if target > 0 and curr < target:
            rem = round(target - curr, 2)
            notifications.append(
                {
                    "type": "savings",
                    "severity": "info",
                    "message": f"Savings goal '{g['name']}': {fmt_curr(rem, curr_code)} remaining to reach {fmt_curr(target, curr_code, 0)}.",
                }
            )

    return {
        "currency": curr_code,
        "available_months": available_months,
        "active_month": active_month,
        "kpis": {
            "total_spend": total_spend,
            "month_spend": month_spend,
            "avg_daily_spend": avg_daily_spend,
            "transaction_count": tx_count,
            "mom_change_pct": mom_change_pct,
            "total_budget": total_budget,
            "remaining_balance": remaining_balance,
            "total_savings": total_savings,
            "budget_used_pct": budget_used_pct,
            "projected_month_spend": projected_eom,
            "next_month_prediction": next_month_prediction,
            "top_category": top_category,
        },
        "category_breakdown": category_breakdown,
        "daily_trend": daily_trend,
        "monthly_category_stacked": monthly_category_stacked,
        "weekday_pattern": weekday_pattern,
        "anomalies": anomalies,
        "saving_tips": tips,
        "notifications": notifications,
    }


def answer_chatbot_query(
    question: str,
    insights: Dict[str, Any],
    goals: List[Dict[str, Any]],
) -> str:
    """Answers natural-language questions about expenses, budgets, forecasts, and savings."""
    q = question.lower().strip()
    if not q:
        return "Ask me anything about your spending, budgets, forecasts, anomalies, or savings goals!"

    curr_code = insights.get("currency", "INR")
    k = insights["kpis"]
    cats = insights["category_breakdown"]
    cat_map = {c["category"].lower(): c for c in cats}

    # Check if user asked about a specific category
    for cat_lower, c in cat_map.items():
        if cat_lower in q:
            return (
                f"In the selected view, you spent {fmt_curr(c['amount'], curr_code)} on {c['category']} "
                f"({c['share_pct']}% of total spend across {c['count']} transactions). "
                f"Your monthly {c['category']} budget is {fmt_curr(c['budget'], curr_code)} ({c['budget_pct']}% used)."
            )

    if any(w in q for w in ("predict", "forecast", "next month", "projection")):
        return (
            f"Based on ML linear regression, your active month ({insights['active_month']}) is projected to finish at "
            f"{fmt_curr(k['projected_month_spend'], curr_code)}, and next month's predicted total spend is {fmt_curr(k['next_month_prediction'], curr_code)}."
        )

    if any(w in q for w in ("budget", "remaining", "left", "balance")):
        return (
            f"Your total monthly budget is {fmt_curr(k['total_budget'], curr_code)}. You have spent {fmt_curr(k['month_spend'], curr_code)} "
            f"({k['budget_used_pct']}% used), leaving a remaining balance of {fmt_curr(k['remaining_balance'], curr_code)}."
        )

    if any(w in q for w in ("save", "saving", "tip", "advice", "reduce", "cut")):
        tips = insights.get("saving_tips", [])
        if tips:
            top_tip = tips[0]
            return f"Top AI Tip — {top_tip['title']}: {top_tip['detail']} ({top_tip['impact']})."
        return "Your spending is on track! Keep logging daily expenses for tailored saving tips."

    if any(w in q for w in ("goal", "target", "fund")):
        if not goals:
            return "You haven't set any savings goals yet. Add one in the Savings Goal Tracker!"
        summary = "; ".join(
            f"{g['name']}: {fmt_curr(convert_currency(g['current_amount'], 'INR', curr_code), curr_code, 0)}/{fmt_curr(convert_currency(g['target_amount'], 'INR', curr_code), curr_code, 0)}"
            for g in goals[:3]
        )
        return f"Your total savings across {len(goals)} goal(s) is {fmt_curr(k['total_savings'], curr_code)} ({summary})."

    if any(w in q for w in ("unusual", "anomaly", "anomalies", "spike", "weird")):
        anoms = insights.get("anomalies", [])
        if not anoms:
            return "No unusual spending spikes were detected in the current period."
        top = anoms[0]
        return (
            f"Detected {len(anoms)} unusual transaction(s). Highest: {top['title']} on {top['date']} "
            f"for {fmt_curr(top['amount'], curr_code)} ({top['z_score']}σ above {top['category']} average of {fmt_curr(top['category_avg'], curr_code)})."
        )

    if any(w in q for w in ("top", "most", "highest", "total", "spent", "spend")):
        return (
            f"Total scoped spend is {fmt_curr(k['total_spend'], curr_code)} across {k['transaction_count']} transactions "
            f"(daily avg {fmt_curr(k['avg_daily_spend'], curr_code)}). Your top spending category is {k['top_category'] or 'N/A'}."
        )

    return (
        f"Summary for {insights['active_month'] or 'your account'}: Spent {fmt_curr(k['month_spend'], curr_code)} of "
        f"{fmt_curr(k['total_budget'], curr_code)} budget ({fmt_curr(k['remaining_balance'], curr_code)} left). "
        f"Next month ML forecast: {fmt_curr(k['next_month_prediction'], curr_code)}. Ask about a category, budget, tips, or goals!"
    )


def generate_monthly_pdf(
    insights: Dict[str, Any],
    goals: List[Dict[str, Any]],
    user_name: str,
) -> bytes:
    """Generates a multi-section Monthly Financial Report PDF using Matplotlib."""
    buf = io.BytesIO()
    k = insights["kpis"]
    cats = [c for c in insights["category_breakdown"] if c["amount"] > 0]

    curr_code = insights.get("currency", "INR")
    with PdfPages(buf) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69), dpi=150)
        fig.patch.set_facecolor("#ffffff")

        # Title & KPI header
        fig.text(0.06, 0.95, "FinPulse · Monthly Financial Insights Report", fontsize=17, fontweight="bold", color="#0f172a")
        fig.text(
            0.06,
            0.925,
            f"Account: {user_name}   |   Period: {insights['active_month'] or 'All'}   |   Currency: {curr_code}   |   Generated: {date.today().isoformat()}",
            fontsize=9.5,
            color="#475569",
        )

        kpi_line = (
            f"Total Spend: {curr_code} {k['total_spend']:,.2f}   |   "
            f"Budget: {curr_code} {k['total_budget']:,.2f}   |   "
            f"Remaining: {curr_code} {k['remaining_balance']:,.2f}   |   "
            f"ML Forecast: {curr_code} {k['next_month_prediction']:,.2f}"
        )
        fig.text(
            0.06,
            0.89,
            kpi_line,
            fontsize=8.5,
            fontweight="bold",
            color="#1e293b",
            bbox=dict(boxstyle="round,pad=0.45", facecolor="#f1f5f9", edgecolor="#cbd5e1"),
        )

        # Chart 1: Category Breakdown Bar
        ax1 = fig.add_axes([0.08, 0.62, 0.38, 0.22])
        if cats:
            names = [c["category"] for c in cats]
            vals = [c["amount"] for c in cats]
            ax1.barh(names[::-1], vals[::-1], color="#6366f1")
            ax1.set_title(f"Spending by Category ({curr_code})", fontsize=10, fontweight="bold")
            ax1.tick_params(labelsize=8)
        else:
            ax1.text(0.5, 0.5, "No category data", ha="center", va="center")
            ax1.axis("off")

        # Chart 2: Daily Trend Line
        ax2 = fig.add_axes([0.55, 0.62, 0.39, 0.22])
        trend = insights.get("daily_trend", [])
        if trend:
            ax2.plot([d["amount"] for d in trend], color="#6366f1", linewidth=1.2, label="Daily")
            ax2.plot([d["rolling_avg"] for d in trend], color="#0891b2", linewidth=1.6, linestyle="--", label="7d Avg")
            ax2.set_title("Daily Trend & 7-Day Avg", fontsize=10, fontweight="bold")
            ax2.legend(fontsize=7.5)
            ax2.tick_params(labelsize=8)
        else:
            ax2.text(0.5, 0.5, "No trend data", ha="center", va="center")
            ax2.axis("off")

        # Budget & Category Summary Table
        y_cursor = 0.55
        fig.text(0.06, y_cursor, f"Category Budget Utilization ({curr_code})", fontsize=11, fontweight="bold", color="#0f172a")
        y_cursor -= 0.025
        for c in insights["category_breakdown"]:
            line = f"- {c['category']:<14} Spend: {curr_code} {c['month_amount']:>9,.2f}   /   Budget: {curr_code} {c['budget']:>9,.2f}   ({c['budget_pct']}%)"
            fig.text(0.07, y_cursor, line, fontsize=8.5, family="monospace", color="#1e293b")
            y_cursor -= 0.022

        # AI Tips
        y_cursor -= 0.02
        fig.text(0.06, y_cursor, "AI Financial Insights & Saving Tips", fontsize=11, fontweight="bold", color="#0f172a")
        y_cursor -= 0.025
        for tip in insights.get("saving_tips", [])[:4]:
            detail_clean = tip["detail"]
            impact_clean = tip["impact"]
            for code, meta in CURRENCIES.items():
                detail_clean = detail_clean.replace(meta["symbol"], f"{code} ")
                impact_clean = impact_clean.replace(meta["symbol"], f"{code} ")
            fig.text(0.07, y_cursor, f"- {tip['title']} ({impact_clean}): {detail_clean}", fontsize=8.5, color="#334155")
            y_cursor -= 0.024

        # Savings Goals
        if goals:
            y_cursor -= 0.02
            fig.text(0.06, y_cursor, "Savings Goals Progress", fontsize=11, fontweight="bold", color="#0f172a")
            y_cursor -= 0.025
            for g in goals[:4]:
                g_cur = convert_currency(float(g["current_amount"]), "INR", curr_code)
                g_tgt = convert_currency(float(g["target_amount"]), "INR", curr_code)
                pct = round((g_cur / max(g_tgt, 1.0)) * 100.0, 1)
                fig.text(
                    0.07,
                    y_cursor,
                    f"- {g['name']}: {curr_code} {g_cur:,.2f} / {curr_code} {g_tgt:,.2f} ({pct}%)",
                    fontsize=8.5,
                    color="#334155",
                )
                y_cursor -= 0.022

        pdf.savefig(fig)
        plt.close(fig)

    return buf.getvalue()
