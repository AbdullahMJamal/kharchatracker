"""KharchaTracker FastAPI app — offline local finance dashboard."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import analytics, database as db
from .database import CATEGORIES, TYPES
from .ollama_client import (
    answer_ledger_question,
    check_health,
    generate_insights,
    parse_expense_text,
)
from . import voice as voice_stt

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend" / "index.html"
BENCHMARK_JSON = ROOT / "local_gguf_benchmark.json"

app = FastAPI(title="KharchaTracker", version="1.0.0")


@app.on_event("startup")
def on_startup() -> None:
    db.init_db()


# ── Schemas ──────────────────────────────────────────────────────────────


class ParseRequest(BaseModel):
    text: str = Field(min_length=1)
    auto_save: bool = False


class TransactionCreate(BaseModel):
    item: str
    amount: float
    type: Literal["expense", "transfer", "loan_given", "income"]
    category: str
    is_estimated: bool = False
    settled: bool = False
    raw_text: str = ""


class TransactionsCreateRequest(BaseModel):
    transactions: list[TransactionCreate]
    raw_text: str = ""


class TransactionPatch(BaseModel):
    item: Optional[str] = None
    amount: Optional[float] = None
    type: Optional[Literal["expense", "transfer", "loan_given", "income"]] = None
    category: Optional[str] = None
    is_estimated: Optional[bool] = None
    settled: Optional[bool] = None
    raw_text: Optional[str] = None


class BudgetItem(BaseModel):
    category: str
    monthly_limit_pkr: float = Field(gt=0)


class BudgetsUpsertRequest(BaseModel):
    budgets: list[BudgetItem]


class SeedRequest(BaseModel):
    replace: bool = True


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    date_range: str = "all"


class SettlePersonRequest(BaseModel):
    person: str = Field(min_length=1)


def _validate_category(category: str) -> None:
    if category not in CATEGORIES:
        raise HTTPException(400, f"Invalid category. Allowed: {list(CATEGORIES)}")


def _validate_type(tx_type: str) -> None:
    if tx_type not in TYPES:
        raise HTTPException(400, f"Invalid type. Allowed: {list(TYPES)}")


def _date_bounds(range_key: Optional[str]) -> tuple[Optional[str], Optional[str], str]:
    return analytics.resolve_date_range(range_key)


# ── Routes ───────────────────────────────────────────────────────────────


@app.get("/")
def index() -> FileResponse:
    if not FRONTEND.exists():
        raise HTTPException(404, "frontend/index.html missing")
    return FileResponse(FRONTEND)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return await check_health()


@app.get("/api/benchmark")
def benchmark_stats() -> dict[str, Any]:
    if not BENCHMARK_JSON.exists():
        raise HTTPException(404, "local_gguf_benchmark.json missing")
    return json.loads(BENCHMARK_JSON.read_text(encoding="utf-8"))


@app.post("/api/parse")
async def parse_text(body: ParseRequest) -> dict[str, Any]:
    try:
        result = await parse_expense_text(body.text)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Ollama parse failed: {exc}") from exc

    saved: list[dict[str, Any]] = []
    if body.auto_save and result["transactions"]:
        saved = db.insert_transactions(result["transactions"], raw_text=body.text)

    return {
        **result,
        "saved": body.auto_save,
        "saved_transactions": saved,
    }


@app.post("/api/voice")
async def voice_to_text(file: UploadFile = File(...)) -> dict[str, Any]:
    """Offline STT: mic audio → local faster-whisper (CPU int8)."""
    if not voice_stt.whisper_available():
        raise HTTPException(
            status_code=503,
            detail={
                "error": "faster-whisper not installed",
                "hint": voice_stt.install_hint(),
                "message": (
                    "Offline voice requires faster-whisper. "
                    f"Install with: {voice_stt.install_hint()}"
                ),
            },
        )

    filename = (file.filename or "audio.webm").lower()
    suffix = Path(filename).suffix or ".webm"
    if suffix not in {".webm", ".wav", ".ogg", ".mp3", ".m4a", ".mpeg", ".mp4"}:
        suffix = ".webm"

    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty audio upload")

    try:
        transcript = voice_stt.transcribe_audio_bytes(data, suffix=suffix)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "faster-whisper unavailable",
                "hint": voice_stt.install_hint(),
                "message": str(exc),
            },
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Transcription failed: {exc}") from exc

    return {"transcript": transcript or ""}


@app.get("/api/transactions")
def get_transactions(
    q: Optional[str] = Query(None),
    estimated_only: bool = Query(False),
    date_range: str = Query("all"),
) -> dict[str, Any]:
    date_from, date_to, key = _date_bounds(date_range)
    items = db.list_transactions(
        q=q,
        estimated_only=estimated_only,
        date_from=date_from,
        date_to=date_to,
    )
    return {"transactions": items, "count": len(items), "date_range": key}


@app.post("/api/transactions")
def create_transactions(body: TransactionsCreateRequest) -> dict[str, Any]:
    if not body.transactions:
        raise HTTPException(400, "No transactions provided")
    for t in body.transactions:
        _validate_category(t.category)
        _validate_type(t.type)
    inserted = db.insert_transactions(
        [t.model_dump() for t in body.transactions],
        raw_text=body.raw_text,
    )
    return {"transactions": inserted, "count": len(inserted)}


@app.patch("/api/transactions/{tx_id}")
def patch_transaction(tx_id: int, body: TransactionPatch) -> dict[str, Any]:
    data = body.model_dump(exclude_unset=True)
    if "category" in data and data["category"] is not None:
        _validate_category(data["category"])
    if "type" in data and data["type"] is not None:
        _validate_type(data["type"])
    updated = db.update_transaction(tx_id, data)
    if not updated:
        raise HTTPException(404, "Transaction not found")
    return updated


@app.delete("/api/transactions/{tx_id}")
def remove_transaction(tx_id: int) -> dict[str, Any]:
    if not db.delete_transaction(tx_id):
        raise HTTPException(404, "Transaction not found")
    return {"ok": True, "id": tx_id}


@app.get("/api/dashboard")
def dashboard(date_range: str = Query("all")) -> dict[str, Any]:
    return analytics.build_dashboard(range_key=date_range)


@app.get("/api/udhaar")
def udhaar_summary(date_range: str = Query("all")) -> dict[str, Any]:
    date_from, date_to, key = _date_bounds(date_range)
    txs = db.list_transactions(date_from=date_from, date_to=date_to)
    rows = analytics.build_udhaar_by_person(txs)
    return {"udhaar_by_person": rows, "date_range": key, "count": len(rows)}


@app.post("/api/udhaar/settle")
def settle_udhaar(body: SettlePersonRequest) -> dict[str, Any]:
    return analytics.settle_person_udhaar(body.person)


@app.get("/api/budgets")
def get_budgets(date_range: str = Query("month")) -> dict[str, Any]:
    return analytics.build_budget_status(range_key=date_range)


@app.post("/api/budgets")
def set_budgets(body: BudgetsUpsertRequest) -> dict[str, Any]:
    for b in body.budgets:
        _validate_category(b.category)
    db.upsert_budgets([b.model_dump() for b in body.budgets])
    return analytics.build_budget_status()


@app.post("/api/insights")
async def insights(date_range: str = Query("month")) -> dict[str, Any]:
    summary = analytics.insights_summary(range_key=date_range)
    try:
        result = await generate_insights(summary)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Ollama insights failed: {exc}") from exc
    return {**result, "summary_used": summary}


@app.post("/api/ask")
async def ask_ledger(body: AskRequest) -> dict[str, Any]:
    # Recompute aggregates from live SQLite for the selected date range
    # (same numbers as GET /api/dashboard) before phrasing with Ollama.
    facts = analytics.compute_ask_facts(body.question, range_key=body.date_range)
    try:
        result = await answer_ledger_question(body.question, facts)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Ollama ask failed: {exc}") from exc
    return result


@app.post("/api/seed-demo")
def seed_demo(body: SeedRequest = SeedRequest()) -> dict[str, Any]:
    return analytics.seed_demo(replace=body.replace)


@app.get("/api/export/csv")
def export_csv() -> StreamingResponse:
    rows = db.list_transactions()
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "id",
            "created_at",
            "item",
            "amount",
            "type",
            "category",
            "is_estimated",
            "settled",
            "raw_text",
        ],
    )
    writer.writeheader()
    for r in rows:
        writer.writerow(
            {
                **r,
                "is_estimated": int(r["is_estimated"]),
                "settled": int(r["settled"]),
            }
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=kharchatracker_ledger.csv"
        },
    )
