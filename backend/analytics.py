"""Deterministic financial analytics — never delegated to the LLM."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from . import database as db

DateRange = str  # today | week | month | all


def resolve_date_range(
    range_key: Optional[str] = None,
) -> tuple[Optional[str], Optional[str], str]:
    """Return (date_from ISO, date_to ISO, normalized key)."""
    key = (range_key or "all").strip().lower().replace(" ", "_")
    aliases = {
        "this_week": "week",
        "thisweek": "week",
        "this_month": "month",
        "thismonth": "month",
        "all_time": "all",
        "alltime": "all",
    }
    key = aliases.get(key, key)
    if key not in {"today", "week", "month", "all"}:
        key = "all"
    if key == "all":
        return None, None, key

    now = datetime.now(timezone.utc).replace(microsecond=0)
    if key == "today":
        start = now.replace(hour=0, minute=0, second=0)
    elif key == "week":
        start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0
        )
    else:  # month
        start = now.replace(day=1, hour=0, minute=0, second=0)
    return start.isoformat(), now.isoformat(), key


def _filtered_txs(
    range_key: Optional[str] = None,
    transactions: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    date_from, date_to, key = resolve_date_range(range_key)
    if transactions is not None:
        if not date_from:
            return transactions, key

        def _in_range(t: dict[str, Any]) -> bool:
            ts = t.get("created_at") or ""
            if date_from and ts < date_from:
                return False
            if date_to and ts > date_to:
                return False
            return True

        return [t for t in transactions if _in_range(t)], key
    return db.list_transactions(date_from=date_from, date_to=date_to), key


def _sum_by(transactions: list[dict[str, Any]], predicate) -> float:
    return round(sum(t["amount"] for t in transactions if predicate(t)), 2)


def build_dashboard(
    transactions: list[dict[str, Any]] | None = None,
    range_key: Optional[str] = None,
) -> dict[str, Any]:
    txs, key = _filtered_txs(range_key, transactions)
    expenses = [t for t in txs if t["type"] == "expense"]
    income = [t for t in txs if t["type"] == "income"]
    transfers = [t for t in txs if t["type"] == "transfer"]
    loans = [t for t in txs if t["type"] == "loan_given"]
    active_loans = [t for t in loans if not t["settled"]]

    total_expenses = _sum_by(expenses, lambda _: True)
    total_income = _sum_by(income, lambda _: True)
    family_transfers = _sum_by(transfers, lambda _: True)
    active_udhaar = _sum_by(active_loans, lambda _: True)
    net_cash_flow = round(total_income - total_expenses - family_transfers, 2)

    category_breakdown: dict[str, float] = {c: 0.0 for c in db.CATEGORIES}
    for t in expenses:
        category_breakdown[t["category"]] = round(
            category_breakdown.get(t["category"], 0.0) + t["amount"], 2
        )
    category_breakdown_nonzero = {
        k: v for k, v in category_breakdown.items() if v > 0
    }

    estimated = [t for t in txs if t["is_estimated"]]
    exact = [t for t in txs if not t["is_estimated"]]
    total_count = len(txs) or 1
    estimated_ratio = {
        "estimated_count": len(estimated),
        "exact_count": len(exact),
        "estimated_amount": _sum_by(estimated, lambda _: True),
        "exact_amount": _sum_by(exact, lambda _: True),
        "estimated_pct": round(100.0 * len(estimated) / total_count, 1),
        "exact_pct": round(100.0 * len(exact) / total_count, 1),
    }

    return {
        "true_expenses": total_expenses,
        "income": total_income,
        "family_transfers": family_transfers,
        "active_udhaar": active_udhaar,
        "net_cash_flow": net_cash_flow,
        "category_breakdown": category_breakdown_nonzero,
        "category_breakdown_all": category_breakdown,
        "estimated_vs_exact": estimated_ratio,
        "transaction_count": len(txs),
        "pending_loan_count": len(active_loans),
        "estimated_needs_review": len(estimated),
        "date_range": key,
        "udhaar_by_person": build_udhaar_by_person(txs),
    }


def build_budget_status(
    transactions: list[dict[str, Any]] | None = None,
    budgets: list[dict[str, Any]] | None = None,
    range_key: Optional[str] = None,
) -> dict[str, Any]:
    # Budgets are monthly — default to this month unless caller overrides
    effective = range_key if range_key else "month"
    if effective == "all":
        effective = "month"
    txs, key = _filtered_txs(effective, transactions)
    budget_rows = budgets if budgets is not None else db.list_budgets()
    spent: dict[str, float] = {c: 0.0 for c in db.CATEGORIES}
    for t in txs:
        if t["type"] == "expense":
            spent[t["category"]] = round(spent.get(t["category"], 0.0) + t["amount"], 2)

    items = []
    alerts = []
    for b in budget_rows:
        cat = b["category"]
        limit = float(b["monthly_limit_pkr"])
        used = float(spent.get(cat, 0.0))
        pct = round((used / limit) * 100, 1) if limit > 0 else 0.0
        over = used > limit
        remaining = round(limit - used, 2)
        row = {
            "category": cat,
            "monthly_limit_pkr": limit,
            "spent_pkr": used,
            "remaining_pkr": remaining,
            "burn_pct": pct,
            "over_budget": over,
            "alert": over or pct >= 85.0,
        }
        items.append(row)
        if row["alert"]:
            if over:
                alerts.append(
                    f"{cat}: over budget by PKR {abs(remaining):,.0f} "
                    f"({pct:.0f}% burn)"
                )
            else:
                alerts.append(f"{cat}: {pct:.0f}% of monthly PKR limit used")

    items.sort(key=lambda x: x["burn_pct"], reverse=True)
    return {"budgets": items, "alerts": alerts, "date_range": key}


def insights_summary(range_key: Optional[str] = None) -> dict[str, Any]:
    """Compact deterministic payload for the local savings coach."""
    # Always fresh SQLite reads — same aggregates as dashboard/budgets endpoints
    dash = build_dashboard(range_key=range_key or "month")
    budgets = build_budget_status(range_key=range_key or "month")
    top_categories = sorted(
        dash["category_breakdown"].items(), key=lambda kv: kv[1], reverse=True
    )[:5]
    budget_status = [
        {
            "category": b["category"],
            "monthly_limit_pkr": b["monthly_limit_pkr"],
            "spent_pkr": b["spent_pkr"],
            "remaining_pkr": b["remaining_pkr"],
            "burn_pct": b["burn_pct"],
            "over_budget": b["over_budget"],
            "alert": b["alert"],
        }
        for b in budgets["budgets"]
        if b["spent_pkr"] > 0 or b["alert"]
    ]
    return {
        "true_expenses_pkr": dash["true_expenses"],
        "income_pkr": dash["income"],
        "family_transfers_pkr": dash["family_transfers"],
        "active_udhaar_pkr": dash["active_udhaar"],
        "net_cash_flow_pkr": dash["net_cash_flow"],
        "top_expense_categories": [
            {"category": c, "amount_pkr": a} for c, a in top_categories
        ],
        "budget_status": budget_status,
        "estimated_items": dash["estimated_vs_exact"]["estimated_count"],
        "estimated_pct": dash["estimated_vs_exact"]["estimated_pct"],
        "budget_alerts": budgets["alerts"][:5],
        "over_budget_categories": [
            b["category"] for b in budgets["budgets"] if b["over_budget"]
        ],
        "date_range": dash["date_range"],
    }


_PERSON_STOP = {
    "ka",
    "ki",
    "ke",
    "ko",
    "se",
    "mein",
    "main",
    "pe",
    "par",
    "and",
    "the",
    "a",
    "an",
    "to",
    "for",
    "of",
    "via",
    "from",
    "with",
    "udhaar",
    "loan",
    "lent",
    "gave",
    "diye",
    "diya",
    "easypaisa",
    "jazzcash",
    "raast",
    "around",
    "approx",
    "taqreeban",
    "wapas",
    "repayment",
    "paid",
    "payment",
    "demo",
}


def extract_person_name(text: str) -> str:
    """Best-effort person label from a loan / repayment item string."""
    raw = (text or "").strip()
    if not raw:
        return "Unknown"

    lower = raw.lower()
    patterns = [
        r"(?:lent|loaned|udhaar)\s+(?:to\s+)?([A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24})",
        r"([A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24})\s+ko\s+(?:diye|diya|udhaar|loan)",
        r"(?:easypaisa|jazzcash|raast)\s+(?:kiya\s+)?([A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24})",
        r"([A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24})\s+(?:se\s+)?(?:udhaar\s+)?wapas",
        r"([A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24})\s+ko\s+udhaar",
    ]
    for pat in patterns:
        m = re.search(pat, raw, flags=re.IGNORECASE)
        if m:
            name = m.group(1).strip(" ,.-")
            if name.lower() not in _PERSON_STOP and len(name) > 1:
                return name.title() if name.isascii() else name

    # Fallback: first non-stopword token that looks like a name
    tokens = re.findall(r"[A-Za-z\u0600-\u06FF][\w\u0600-\u06FF']{1,24}", raw)
    for tok in tokens:
        if tok.lower() in _PERSON_STOP:
            continue
        if tok.isdigit():
            continue
        return tok.title() if tok.isascii() else tok
    return "Unknown"


def _is_repayment(t: dict[str, Any]) -> bool:
    blob = f"{t.get('item', '')} {t.get('raw_text', '')}".lower()
    return any(
        k in blob
        for k in (
            "udhaar wapas",
            "wapas mil",
            "wapas aya",
            "wapas aaya",
            "loan repaid",
            "repaid",
            "repayment",
            "returned udhaar",
        )
    )


def build_udhaar_by_person(
    transactions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    txs = transactions if transactions is not None else db.list_transactions()
    people: dict[str, dict[str, Any]] = {}

    def _bucket(name: str) -> dict[str, Any]:
        key = name.lower()
        if key not in people:
            people[key] = {
                "person": name,
                "loaned_pkr": 0.0,
                "repaid_pkr": 0.0,
                "outstanding_pkr": 0.0,
                "loan_ids": [],
                "repayment_ids": [],
                "active_loan_count": 0,
            }
        return people[key]

    for t in txs:
        if t["type"] == "loan_given":
            name = extract_person_name(t["item"] or t.get("raw_text", ""))
            b = _bucket(name)
            b["loaned_pkr"] = round(b["loaned_pkr"] + t["amount"], 2)
            b["loan_ids"].append(t["id"])
            if not t["settled"]:
                b["outstanding_pkr"] = round(b["outstanding_pkr"] + t["amount"], 2)
                b["active_loan_count"] += 1
            else:
                # Settled loans count as repaid if no separate repayment row
                b["repaid_pkr"] = round(b["repaid_pkr"] + t["amount"], 2)
        elif _is_repayment(t):
            name = extract_person_name(t["item"] or t.get("raw_text", ""))
            b = _bucket(name)
            b["repaid_pkr"] = round(b["repaid_pkr"] + t["amount"], 2)
            b["repayment_ids"].append(t["id"])
            # Reduce outstanding if repayment logged separately
            if b["outstanding_pkr"] > 0:
                b["outstanding_pkr"] = round(
                    max(0.0, b["outstanding_pkr"] - t["amount"]), 2
                )

    rows = list(people.values())
    rows.sort(key=lambda r: (-r["outstanding_pkr"], -r["loaned_pkr"], r["person"]))
    return rows


def settle_person_udhaar(person: str) -> dict[str, Any]:
    updated = db.settle_loans_for_person(person)
    return {
        "person": person,
        "settled_count": len(updated),
        "transactions": updated,
        "udhaar_by_person": build_udhaar_by_person(),
    }


def compute_ask_facts(
    question: str,
    range_key: Optional[str] = None,
) -> dict[str, Any]:
    """Deterministic aggregates for Ask-Your-Ledger before calling Ollama.

    Always recomputes from the live SQLite ledger (same path as GET /api/dashboard)
    and honors the selected date range so Ask totals match KPI cards.
    """
    q = (question or "").strip()
    q_lower = q.lower()
    _, _, key = resolve_date_range(range_key or "all")
    # Fresh SQLite dashboard for this range — never reuse a stale in-memory snapshot
    dash = build_dashboard(range_key=key)
    date_from, date_to, _ = resolve_date_range(key)
    txs = db.list_transactions(date_from=date_from, date_to=date_to)
    udhaar = build_udhaar_by_person(txs)

    highlights: list[str] = []
    matched: dict[str, Any] = {}

    # Merchant / keyword spend (e.g. Foodpanda, Bykea, Careem)
    merchant_hints = [
        "foodpanda",
        "bykea",
        "careem",
        "indrive",
        "uber",
        "jazz",
        "ufone",
        "telenor",
        "zong",
        "netflix",
        "stormfiber",
        "ptcl",
        "ke electric",
        "kesco",
        "metro",
        "chai",
        "petrol",
        "fuel",
        "sabzi",
        "grocery",
        "groceries",
    ]
    for word in merchant_hints:
        if word in q_lower:
            hits = [
                t
                for t in txs
                if word in f"{t.get('item', '')} {t.get('raw_text', '')}".lower()
            ]
            total = _sum_by(hits, lambda _: True)
            matched["merchant"] = word
            matched["merchant_total_pkr"] = total
            matched["merchant_count"] = len(hits)
            highlights.append(
                f"{word.title()} spend in range '{key}': PKR {total:,.0f} across {len(hits)} entries."
            )
            break

    # Category questions
    for cat in db.CATEGORIES:
        cat_l = cat.lower()
        short = cat_l.split("&")[0].strip()
        if cat_l in q_lower or short in q_lower or cat_l.replace(" & ", " ") in q_lower:
            amt = dash["category_breakdown_all"].get(cat, 0.0)
            matched["category"] = cat
            matched["category_total_pkr"] = amt
            highlights.append(f"{cat} total: PKR {amt:,.0f}.")
            break

    # Udhaar questions
    if any(
        k in q_lower
        for k in ("udhaar", "owe", "owes", "loan", "lent", "pending", "kis ne", "who still")
    ):
        pending = [p for p in udhaar if p["outstanding_pkr"] > 0]
        matched["pending_udhaar"] = pending
        matched["active_udhaar_pkr"] = dash["active_udhaar"]
        if pending:
            parts = [
                f"{p['person']} owes PKR {p['outstanding_pkr']:,.0f}" for p in pending
            ]
            highlights.append(
                "Pending udhaar: " + "; ".join(parts) + f". Total PKR {dash['active_udhaar']:,.0f}."
            )
        else:
            highlights.append("No pending udhaar in this date range.")

    # Income / expenses / transfers overview
    if any(k in q_lower for k in ("income", "salary", "kamaya", "earnings")):
        highlights.append(f"Income: PKR {dash['income']:,.0f}.")
        matched["income_pkr"] = dash["income"]
    if any(k in q_lower for k in ("expense", "kharcha", "spend", "spent", "laga", "lagaya")):
        highlights.append(f"True expenses: PKR {dash['true_expenses']:,.0f}.")
        matched["true_expenses_pkr"] = dash["true_expenses"]
    if any(k in q_lower for k in ("transfer", "family", "ghar", "amma", "sister", "bhai")):
        highlights.append(f"Family transfers: PKR {dash['family_transfers']:,.0f}.")
        matched["family_transfers_pkr"] = dash["family_transfers"]

    if not highlights:
        top = sorted(
            dash["category_breakdown"].items(), key=lambda kv: kv[1], reverse=True
        )[:3]
        top_str = ", ".join(f"{c} PKR {a:,.0f}" for c, a in top) or "none"
        highlights.append(
            f"Range '{key}': expenses PKR {dash['true_expenses']:,.0f}, "
            f"income PKR {dash['income']:,.0f}, transfers PKR {dash['family_transfers']:,.0f}, "
            f"pending udhaar PKR {dash['active_udhaar']:,.0f}. Top categories: {top_str}."
        )

    summary_line = " ".join(highlights)
    return {
        "question": q,
        "date_range": key,
        "dashboard": {
            "true_expenses": dash["true_expenses"],
            "income": dash["income"],
            "family_transfers": dash["family_transfers"],
            "active_udhaar": dash["active_udhaar"],
            "net_cash_flow": dash["net_cash_flow"],
            "category_breakdown": dash["category_breakdown"],
            "transaction_count": dash["transaction_count"],
        },
        "udhaar_by_person": udhaar,
        "matched": matched,
        "highlights": highlights,
        "summary_line": summary_line,
        "answer_seed": summary_line,
    }


DEMO_ENTRIES: list[dict[str, Any]] = [
    {
        "raw_text": "demo: Foodpanda late night 2500",
        "item": "Foodpanda late night",
        "amount": 2500,
        "type": "expense",
        "category": "Food & Chai",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: Bykea 500",
        "item": "Bykea",
        "amount": 500,
        "type": "expense",
        "category": "Fuel & Transport",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: sister ko diye 3500",
        "item": "sister ko diye",
        "amount": 3500,
        "type": "transfer",
        "category": "Family & Personal Transfer",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: mobile package 600",
        "item": "mobile package",
        "amount": 600,
        "type": "expense",
        "category": "Bills & Recharge",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: client payment 32000",
        "item": "client payment",
        "amount": 32000,
        "type": "income",
        "category": "Other",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: petrol around 3k",
        "item": "petrol",
        "amount": 3000,
        "type": "expense",
        "category": "Fuel & Transport",
        "is_estimated": True,
    },
    {
        "raw_text": "demo: sabzi mandi taqreeban 1200",
        "item": "sabzi mandi",
        "amount": 1200,
        "type": "expense",
        "category": "Groceries",
        "is_estimated": True,
    },
    {
        "raw_text": "demo: chai + paratha 180",
        "item": "chai + paratha",
        "amount": 180,
        "type": "expense",
        "category": "Food & Chai",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: easypaisa dost ko 2000 udhaar",
        "item": "easypaisa dost ko udhaar",
        "amount": 2000,
        "type": "loan_given",
        "category": "Other",
        "is_estimated": False,
        "settled": False,
    },
    {
        "raw_text": "demo: StormFiber 2900",
        "item": "StormFiber",
        "amount": 2900,
        "type": "expense",
        "category": "Bills & Recharge",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: clothes shopping approx 4500",
        "item": "clothes shopping",
        "amount": 4500,
        "type": "expense",
        "category": "Shopping",
        "is_estimated": True,
    },
    {
        "raw_text": "demo: amma ko diye 5000 for meds",
        "item": "amma ko diye for meds",
        "amount": 5000,
        "type": "transfer",
        "category": "Family & Personal Transfer",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: Careem office 420",
        "item": "Careem office",
        "amount": 420,
        "type": "expense",
        "category": "Fuel & Transport",
        "is_estimated": False,
    },
    {
        "raw_text": "demo: lent colleague 1500",
        "item": "lent colleague",
        "amount": 1500,
        "type": "loan_given",
        "category": "Other",
        "is_estimated": False,
        "settled": False,
    },
]


def seed_demo(replace: bool = True) -> dict[str, Any]:
    cleared = 0
    if replace:
        cleared = db.clear_transactions()
    inserted = db.insert_transactions(DEMO_ENTRIES)
    return {
        "cleared": cleared,
        "inserted": len(inserted),
        "transactions": inserted,
        "dashboard": build_dashboard(),
    }
