"""SQLite persistence for KharchaTracker transactions and budgets."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Iterable, Optional

DB_PATH = Path(__file__).resolve().parent / "kharchatracker.db"

CATEGORIES = (
    "Fuel & Transport",
    "Food & Chai",
    "Groceries",
    "Bills & Recharge",
    "Family & Personal Transfer",
    "Shopping",
    "Other",
)

TYPES = ("expense", "transfer", "loan_given", "income")

DEFAULT_BUDGETS: dict[str, float] = {
    "Fuel & Transport": 12000,
    "Food & Chai": 15000,
    "Groceries": 20000,
    "Bills & Recharge": 10000,
    "Family & Personal Transfer": 15000,
    "Shopping": 8000,
    "Other": 5000,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_text TEXT NOT NULL,
                item TEXT NOT NULL,
                amount REAL NOT NULL,
                type TEXT NOT NULL CHECK(type IN (
                    'expense', 'transfer', 'loan_given', 'income'
                )),
                category TEXT NOT NULL,
                is_estimated INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                settled INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS budgets (
                category TEXT PRIMARY KEY,
                monthly_limit_pkr REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tx_type ON transactions(type);
            CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category);
            CREATE INDEX IF NOT EXISTS idx_tx_estimated ON transactions(is_estimated);
            """
        )
        for category, limit in DEFAULT_BUDGETS.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO budgets (category, monthly_limit_pkr, updated_at)
                VALUES (?, ?, ?)
                """,
                (category, limit, _utc_now()),
            )


def _row_to_tx(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "raw_text": row["raw_text"],
        "item": row["item"],
        "amount": float(row["amount"]),
        "type": row["type"],
        "category": row["category"],
        "is_estimated": bool(row["is_estimated"]),
        "created_at": row["created_at"],
        "settled": bool(row["settled"]),
    }


def insert_transactions(
    items: Iterable[dict[str, Any]],
    raw_text: str = "",
) -> list[dict[str, Any]]:
    created_at = _utc_now()
    inserted: list[dict[str, Any]] = []
    with get_conn() as conn:
        for item in items:
            cur = conn.execute(
                """
                INSERT INTO transactions
                    (raw_text, item, amount, type, category, is_estimated, created_at, settled)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    raw_text or item.get("raw_text", ""),
                    item["item"],
                    float(item["amount"]),
                    item["type"],
                    item["category"],
                    1 if item.get("is_estimated") else 0,
                    item.get("created_at") or created_at,
                    1 if item.get("settled") else 0,
                ),
            )
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
            inserted.append(_row_to_tx(row))
    return inserted


def list_transactions(
    q: Optional[str] = None,
    estimated_only: bool = False,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if estimated_only:
        clauses.append("is_estimated = 1")
    if q:
        clauses.append(
            "(item LIKE ? OR raw_text LIKE ? OR category LIKE ? OR type LIKE ?)"
        )
        like = f"%{q}%"
        params.extend([like, like, like, like])
    if date_from:
        clauses.append("datetime(created_at) >= datetime(?)")
        params.append(date_from)
    if date_to:
        clauses.append("datetime(created_at) <= datetime(?)")
        params.append(date_to)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM transactions {where} ORDER BY datetime(created_at) DESC, id DESC"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_tx(r) for r in rows]


def settle_loans_for_person(person: str) -> list[dict[str, Any]]:
    """Mark unsettled loan_given rows matching a person name as settled."""
    person = (person or "").strip()
    if not person:
        return []
    like = f"%{person}%"
    updated: list[dict[str, Any]] = []
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM transactions
            WHERE type = 'loan_given' AND settled = 0
              AND (item LIKE ? OR raw_text LIKE ?)
            """,
            (like, like),
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE transactions SET settled = 1 WHERE id = ?",
                (row["id"],),
            )
            refreshed = conn.execute(
                "SELECT * FROM transactions WHERE id = ?", (row["id"],)
            ).fetchone()
            updated.append(_row_to_tx(refreshed))
    return updated


def get_transaction(tx_id: int) -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
    return _row_to_tx(row) if row else None


def update_transaction(tx_id: int, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
    allowed = {
        "item",
        "amount",
        "type",
        "category",
        "is_estimated",
        "settled",
        "raw_text",
    }
    updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not updates:
        return get_transaction(tx_id)

    if "is_estimated" in updates:
        updates["is_estimated"] = 1 if updates["is_estimated"] else 0
    if "settled" in updates:
        updates["settled"] = 1 if updates["settled"] else 0
    if "amount" in updates:
        updates["amount"] = float(updates["amount"])

    cols = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [tx_id]
    with get_conn() as conn:
        cur = conn.execute(
            f"UPDATE transactions SET {cols} WHERE id = ?",
            values,
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
    return _row_to_tx(row)


def delete_transaction(tx_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        return cur.rowcount > 0


def clear_transactions() -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM transactions")
        return cur.rowcount


def list_budgets() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT category, monthly_limit_pkr, updated_at FROM budgets ORDER BY category"
        ).fetchall()
    return [
        {
            "category": r["category"],
            "monthly_limit_pkr": float(r["monthly_limit_pkr"]),
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def upsert_budgets(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    now = _utc_now()
    with get_conn() as conn:
        for item in items:
            conn.execute(
                """
                INSERT INTO budgets (category, monthly_limit_pkr, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(category) DO UPDATE SET
                    monthly_limit_pkr = excluded.monthly_limit_pkr,
                    updated_at = excluded.updated_at
                """,
                (item["category"], float(item["monthly_limit_pkr"]), now),
            )
    return list_budgets()
