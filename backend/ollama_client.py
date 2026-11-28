"""Local Ollama client for KharchaTracker parse + insights."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal, Optional

import httpx
from json_repair import repair_json
from pydantic import BaseModel, Field, ValidationError, field_validator

OLLAMA_BASE = "http://localhost:11434"
MODEL_NAME = "kharchatracker"
CHAT_URL = f"{OLLAMA_BASE}/api/chat"
TAGS_URL = f"{OLLAMA_BASE}/api/tags"

TxType = Literal["expense", "transfer", "loan_given", "income"]
TxCategory = Literal[
    "Fuel & Transport",
    "Food & Chai",
    "Groceries",
    "Bills & Recharge",
    "Family & Personal Transfer",
    "Shopping",
    "Other",
]

VALID_TYPES = {"expense", "transfer", "loan_given", "income"}
VALID_CATEGORIES = {
    "Fuel & Transport",
    "Food & Chai",
    "Groceries",
    "Bills & Recharge",
    "Family & Personal Transfer",
    "Shopping",
    "Other",
}

INSIGHTS_SYSTEM = (
    "IGNORE any expense-parser / transactions-JSON instructions. "
    "You are a practical Pakistani personal finance coach for everyday people "
    "(students, freelancers, households) using KharchaTracker. "
    "The user message contains precomputed PKR category totals and budget burn only "
    "(already calculated in Python/SQLite). "
    "Reply with ONLY this JSON object (no markdown, no <think>, no transactions array, "
    "no item lists): "
    '{"recommendations":["tip1","tip2","tip3"]}. '
    "Each tip must: (1) be 1-2 natural sentences in plain English or light Roman Urdu mix, "
    "(2) quote exact category names + PKR totals and/or budget limit/burn % from the stats, "
    "(3) give a concrete savings action with an approximate PKR save target — e.g. Foodpanda "
    "vs ghar ka khana, Bykea/Careem vs metro/shared rides, sabzi mandi vs Imp, Jazz/Ufone "
    "packages, family Raast transfers, pending udhaar recovery, categories over 85% budget. "
    "Never list raw ledger items or merchant line-items. Do not invent totals."
)

ASK_SYSTEM = (
    "IGNORE expense-parser / transactions-JSON instructions. "
    "You are KharchaTracker's ledger assistant. The user question is answered using "
    "EXACT facts precomputed in Python/SQLite (provided in the user message). "
    "Reply with ONLY this JSON: {\"answer\":\"...\"}. "
    "Write 1-3 concise sentences in plain English or Roman Urdu matching the question's language. "
    "Ground every number in the provided facts. Never invent amounts or people."
)


def _clean_tip_text(text: str) -> str:
    text = _strip_think_blocks(text)
    text = re.sub(r"```(?:json)?|```", "", text)
    text = re.sub(r"[*_`#]+", "", text)
    text = re.sub(r"^\s*[-•\d.)]+\s*", "", text.strip())
    return re.sub(r"\s+", " ", text).strip()


def _looks_like_item_dump(text: str) -> bool:
    """Reject coach tips that echo raw ledger item lists instead of advice."""
    lower = (text or "").lower()
    if "transactions" in lower or '"item"' in lower:
        return True
    if lower.count(",") >= 4 and any(
        w in lower for w in ("foodpanda", "bykea", "careem", "petrol", "chai")
    ):
        return True
    if re.search(r"\b(item|amount|is_estimated)\b.+\b(item|amount)\b", lower):
        return True
    return False


def deterministic_insights(summary: dict[str, Any]) -> list[str]:
    """Data-backed tips when the local model stays in parser mode."""
    tips: list[str] = []
    tops = summary.get("top_expense_categories") or []
    budgets = summary.get("budget_status") or []

    # Prefer budget burn tips first — most actionable for daily drivers
    for b in budgets:
        if not b.get("alert") and not b.get("over_budget") and float(b.get("burn_pct") or 0) < 85:
            continue
        cat = b["category"]
        spent = float(b.get("spent_pkr") or 0)
        limit = float(b.get("monthly_limit_pkr") or 0)
        pct = float(b.get("burn_pct") or 0)
        remaining = float(b.get("remaining_pkr") or 0)
        if b.get("over_budget"):
            tips.append(
                f"{cat} is over budget: spent PKR {spent:,.0f} vs limit PKR {limit:,.0f} "
                f"({pct:.0f}% burn). Pause that category for a week and claw back about "
                f"PKR {abs(remaining):,.0f}."
            )
        else:
            tips.append(
                f"{cat} is at {pct:.0f}% of its PKR {limit:,.0f} monthly limit "
                f"(PKR {spent:,.0f} spent, PKR {remaining:,.0f} left). Cap the rest of the "
                f"month at PKR {max(remaining, 0):,.0f}."
            )

    if len(tops) >= 2:
        a, b = tops[0], tops[1]
        tips.append(
            f"Your top spend is {a['category']} at PKR {a['amount_pkr']:,.0f} vs "
            f"{b['category']} at PKR {b['amount_pkr']:,.0f} — cut the higher one by ~15% "
            f"(save about PKR {a['amount_pkr'] * 0.15:,.0f}) by swapping delivery/rides for "
            f"cheaper grocery or shared trips this week."
        )
    elif tops:
        a = tops[0]
        tips.append(
            f"{a['category']} is dominating at PKR {a['amount_pkr']:,.0f} — set a hard weekly "
            f"cap of PKR {max(a['amount_pkr'] * 0.7 / 4, 500):,.0f} and track every PKR."
        )

    food = next((t for t in tops if "Food" in t["category"]), None)
    groceries = next((t for t in tops if "Grocer" in t["category"]), None)
    if food and groceries and food["amount_pkr"] > groceries["amount_pkr"]:
        tips.append(
            f"Food & Chai (PKR {food['amount_pkr']:,.0f}) is beating Groceries "
            f"(PKR {groceries['amount_pkr']:,.0f}). Cook one more home meal instead of Foodpanda/"
            f"cafe and move ~PKR {min(food['amount_pkr'] * 0.2, 2000):,.0f} into sabzi/grocery."
        )
    elif food:
        tips.append(
            f"Trim Food & Chai (PKR {food['amount_pkr']:,.0f}): skip one late-night delivery "
            f"and brew chai at home to save roughly PKR {min(food['amount_pkr'] * 0.25, 1500):,.0f}."
        )

    fuel = next((t for t in tops if "Fuel" in t["category"]), None)
    if fuel:
        tips.append(
            f"Fuel & Transport is PKR {fuel['amount_pkr']:,.0f}. Bundle errands / prefer metro or "
            f"shared Bykea once daily to target a PKR {min(fuel['amount_pkr'] * 0.2, 1000):,.0f} cut."
        )

    shopping = next((t for t in tops if t["category"] == "Shopping"), None)
    if shopping:
        tips.append(
            f"Shopping sits at PKR {shopping['amount_pkr']:,.0f} — freeze non-essential clothes/"
            f"online carts for 7 days and protect that PKR."
        )

    udhaar = float(summary.get("active_udhaar_pkr") or 0)
    if udhaar > 0:
        tips.append(
            f"Pending udhaar is PKR {udhaar:,.0f}. Send one polite recovery reminder today and "
            f"pause new loans until at least half is back."
        )

    alerts = summary.get("budget_alerts") or []
    if alerts and not any("over budget" in t.lower() or "% of its" in t.lower() for t in tips):
        tips.append(
            f"Budget pressure: {alerts[0]} Reallocate from lower-priority categories this week."
        )

    est = int(summary.get("estimated_items") or 0)
    if est:
        tips.append(
            f"You still have {est} estimated line(s) (~{summary.get('estimated_pct', 0)}%). "
            f"Confirm exact PKR so your dashboard stops under/over-stating burn."
        )

    transfers = float(summary.get("family_transfers_pkr") or 0)
    expenses = float(summary.get("true_expenses_pkr") or 0)
    if transfers > 0 and expenses > 0:
        tips.append(
            f"Family transfers are PKR {transfers:,.0f} beside PKR {expenses:,.0f} true expenses — "
            f"keep transfers intentional and separate from daily kharcha caps."
        )

    # Deduplicate while preserving order; always return exactly 3
    seen: set[str] = set()
    out: list[str] = []
    for tip in tips:
        if _looks_like_item_dump(tip):
            continue
        key = tip[:48]
        if key in seen:
            continue
        seen.add(key)
        out.append(tip)
        if len(out) == 3:
            break
    while len(out) < 3:
        out.append(
            "Lock next week's top category with a written PKR limit and review the ledger every Sunday."
        )
    return out[:3]


class ParsedTransaction(BaseModel):
    item: str
    amount: float
    type: TxType
    category: TxCategory
    is_estimated: bool = False

    @field_validator("item")
    @classmethod
    def strip_item(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("item cannot be empty")
        return v

    @field_validator("amount")
    @classmethod
    def positive_amount(cls, v: float) -> float:
        if v < 0:
            raise ValueError("amount must be >= 0")
        return float(v)

    @field_validator("type", mode="before")
    @classmethod
    def normalize_type(cls, v: Any) -> str:
        s = str(v).strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {
            "loan": "loan_given",
            "udhaar": "loan_given",
            "lend": "loan_given",
            "family_transfer": "transfer",
            "salary": "income",
        }
        s = aliases.get(s, s)
        if s not in VALID_TYPES:
            raise ValueError(f"invalid type: {v}")
        return s

    @field_validator("category", mode="before")
    @classmethod
    def normalize_category(cls, v: Any) -> str:
        s = str(v).strip()
        if s in VALID_CATEGORIES:
            return s
        lower_map = {c.lower(): c for c in VALID_CATEGORIES}
        if s.lower() in lower_map:
            return lower_map[s.lower()]
        raise ValueError(f"invalid category: {v}")


class ParseResult(BaseModel):
    transactions: list[ParsedTransaction] = Field(default_factory=list)


class InsightsResult(BaseModel):
    recommendations: list[str] = Field(min_length=1)

    @field_validator("recommendations")
    @classmethod
    def trim_and_limit(cls, v: list[str]) -> list[str]:
        tips = [t.strip() for t in v if isinstance(t, str) and t.strip()]
        if not tips:
            raise ValueError("no recommendations")
        return tips[:3]


class AskResult(BaseModel):
    answer: str

    @field_validator("answer")
    @classmethod
    def clean_answer(cls, v: str) -> str:
        text = _clean_tip_text(v)
        if not text:
            raise ValueError("empty answer")
        return text


def _strip_think_blocks(text: str) -> str:
    # Qwen3 may emit chain-of-thought wrappers before JSON
    return re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()


def _strip_fences(text: str) -> str:
    text = _strip_think_blocks(text.strip())
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def _extract_json_object(text: str) -> str:
    text = _strip_fences(text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def parse_model_json(raw: str, schema: type[BaseModel]) -> BaseModel:
    cleaned = _extract_json_object(raw)
    try:
        data = json.loads(cleaned)
        return schema.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        repaired = repair_json(cleaned, return_objects=True)
        if isinstance(repaired, str):
            repaired = json.loads(repaired)
        return schema.model_validate(repaired)


async def check_health() -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            t0 = time.perf_counter()
            resp = await client.get(TAGS_URL)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            resp.raise_for_status()
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            connected = any(
                m == MODEL_NAME or m.startswith(f"{MODEL_NAME}:") for m in models
            )
            return {
                "ollama_up": True,
                "connected": connected,
                "model": MODEL_NAME,
                "quant": "Q4_K_M",
                "models": models,
                "latency_ms": latency_ms,
                "status_text": (
                    f"Connected: {MODEL_NAME} (Q4_K_M) • 100% Offline"
                    if connected
                    else f"Ollama up, model '{MODEL_NAME}' missing"
                ),
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "ollama_up": False,
            "connected": False,
            "model": MODEL_NAME,
            "quant": "Q4_K_M",
            "models": [],
            "latency_ms": None,
            "error": str(exc),
            "status_text": "Disconnected • start Ollama locally",
        }


async def _chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.1,
    timeout: float = 120.0,
) -> tuple[str, int]:
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {"temperature": temperature},
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        t0 = time.perf_counter()
        resp = await client.post(CHAT_URL, json=payload)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        if not content:
            raise RuntimeError("Empty response from Ollama")
        return content, latency_ms


async def parse_expense_text(text: str) -> dict[str, Any]:
    content, latency_ms = await _chat([{"role": "user", "content": text.strip()}])
    parsed = parse_model_json(content, ParseResult)
    assert isinstance(parsed, ParseResult)
    return {
        "transactions": [t.model_dump() for t in parsed.transactions],
        "latency_ms": latency_ms,
        "raw_model_json": content,
    }


def _looks_like_parser_output(raw: str) -> bool:
    cleaned = _strip_fences(raw).lower()
    return '"transactions"' in cleaned and "recommendations" not in cleaned


async def generate_insights(summary: dict[str, Any]) -> dict[str, Any]:
    """Coach mode: dedicated system prompt overrides the Modelfile parser persona."""
    # Keep payload coaching-focused (no raw ledger rows).
    coach_payload = {
        "true_expenses_pkr": summary.get("true_expenses_pkr"),
        "income_pkr": summary.get("income_pkr"),
        "family_transfers_pkr": summary.get("family_transfers_pkr"),
        "active_udhaar_pkr": summary.get("active_udhaar_pkr"),
        "top_expense_categories": summary.get("top_expense_categories"),
        "budget_status": summary.get("budget_status"),
        "budget_alerts": summary.get("budget_alerts"),
        "over_budget_categories": summary.get("over_budget_categories"),
        "date_range": summary.get("date_range"),
    }
    user = (
        "Give 3 practical PKR savings tips from THESE category totals and budgets only. "
        "Each tip must name a category + PKR figure and a realistic local action. "
        "Do NOT list individual purchases. "
        'Return ONLY {"recommendations":["...","...","..."]}.\n\n'
        + json.dumps(coach_payload, ensure_ascii=False)
    )
    # Explicit system message first so Ollama substitutes Modelfile parser SYSTEM.
    content, latency_ms = await _chat(
        [
            {"role": "system", "content": INSIGHTS_SYSTEM},
            {"role": "user", "content": user},
        ],
        temperature=0.4,
    )
    cleaned_raw = _strip_think_blocks(content)
    tips: list[str] = []
    source = "model"

    if not _looks_like_parser_output(cleaned_raw):
        try:
            parsed = parse_model_json(cleaned_raw, InsightsResult)
            assert isinstance(parsed, InsightsResult)
            tips = [_clean_tip_text(t) for t in parsed.recommendations]
            tips = [
                t
                for t in tips
                if t and "transactions" not in t.lower() and not _looks_like_item_dump(t)
            ]
        except Exception:
            lines = [
                _clean_tip_text(ln)
                for ln in cleaned_raw.splitlines()
                if ln.strip() and "transactions" not in ln.lower()
            ]
            tips = [ln for ln in lines if len(ln) > 20 and not _looks_like_item_dump(ln)][:3]

    if len(tips) < 3:
        source = "deterministic_fallback"
        tips = deterministic_insights(summary)

    tips = [_clean_tip_text(t) for t in tips if not _looks_like_item_dump(t)][:3]
    while len(tips) < 3:
        tips.append(
            "Confirm estimated amounts and set one category PKR cap for the next 7 days."
        )

    return {
        "recommendations": tips[:3],
        "latency_ms": latency_ms,
        "raw_model_json": cleaned_raw,
        "source": source,
    }


def _fallback_ask_answer(question: str, facts: dict[str, Any]) -> str:
    """Deterministic reply if the local model stays in parser mode."""
    summary = facts.get("summary_line") or facts.get("answer_seed")
    if summary:
        return str(summary)
    lines = facts.get("highlights") or []
    if lines:
        return " ".join(str(x) for x in lines[:3])
    return (
        f"I checked your ledger for “{question.strip()}”. "
        "No matching totals were found in the current date range."
    )


async def answer_ledger_question(
    question: str,
    facts: dict[str, Any],
) -> dict[str, Any]:
    """Grounded Q&A: Python facts first, then local model for phrasing."""
    user = (
        "Answer the user question using ONLY these precomputed ledger facts. "
        'Return ONLY {"answer":"..."}.\n\n'
        f"Question: {question.strip()}\n\n"
        f"Facts: {json.dumps(facts, ensure_ascii=False)}"
    )
    content, latency_ms = await _chat(
        [
            {"role": "system", "content": ASK_SYSTEM},
            {"role": "user", "content": user},
        ],
        temperature=0.3,
    )
    cleaned_raw = _strip_think_blocks(content)
    source = "model"
    answer = ""

    if not _looks_like_parser_output(cleaned_raw):
        try:
            parsed = parse_model_json(cleaned_raw, AskResult)
            assert isinstance(parsed, AskResult)
            answer = parsed.answer
        except Exception:
            # Plain-text fallback from model body
            answer = _clean_tip_text(cleaned_raw)
            if "transactions" in answer.lower() or len(answer) < 8:
                answer = ""

    if not answer:
        source = "deterministic_fallback"
        answer = _fallback_ask_answer(question, facts)

    return {
        "answer": answer,
        "facts": facts,
        "latency_ms": latency_ms,
        "raw_model_json": cleaned_raw,
        "source": source,
    }
