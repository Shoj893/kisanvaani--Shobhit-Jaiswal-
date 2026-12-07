"""Relational database loader and typed query helpers for KisanVaani."""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import Any

from services.common.config import DATA_PACK_DIR, DB_PATH

NUMERIC_INT_COLS = {
    "qty_available",
    "qty",
    "capacity_quintal",
    "free_quintal",
    "min_booking_quintal",
    "days_overdue",
    "max_sprays_per_season",
    "do_not_spray_if_rain_within_hours",
    "water_litres_per_acre",
    "pre_harvest_interval_days",
}

NUMERIC_FLOAT_COLS = {
    "land_acres",
    "min_price",
    "max_price",
    "modal_price",
    "arrivals_tonnes",
    "msp_rs_per_quintal",
    "coop_procurement_rate_rs_per_quintal",
    "price_rs_per_unit",
    "amount_rs",
    "rate_rs_per_quintal_per_month",
    "quantity_quintal",
    "amount_due_rs",
    "sanctioned_limit_rs",
    "outstanding_rs",
    "interest_rate_pct",
    "prompt_repayment_rate_pct",
    "next_due_amount_rs",
    "member_account_balance_rs",
    "sum_insured_rs",
    "assessed_loss_pct",
    "approved_amount_rs",
    "area_acres",
    "subsidy_rs",
    "max_dose_per_acre",
}

CSV_TABLES = [
    "farmers",
    "staff",
    "mandi_prices",
    "msp_procurement",
    "depots",
    "depot_inventory",
    "orders",
    "cold_storage",
    "storage_bookings",
    "loans",
    "ledger",
    "insurance_claims",
    "schemes",
    "subsidy_applications",
    "chemicals",
    "dose_limits",
    "glossary",
]


def _infer_col_type(col: str) -> str:
    if col in NUMERIC_INT_COLS:
        return "INTEGER"
    if col in NUMERIC_FLOAT_COLS:
        return "REAL"
    return "TEXT"


def _cast_val(col: str, val: str) -> Any:
    if val is None:
        return None
    s = val.strip()
    if s == "":
        return None
    if col in NUMERIC_INT_COLS:
        return int(float(s))
    if col in NUMERIC_FLOAT_COLS:
        return float(s)
    return s


def init_database(
    data_pack_dir: Path = DATA_PACK_DIR,
    db_path: Path = DB_PATH,
    force_reload: bool = False,
) -> Path:
    """Load all 17 structured CSVs into SQLite and create escalations table."""
    if db_path.exists() and not force_reload:
        # Ensure schema exists
        with sqlite3.connect(db_path) as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if set(CSV_TABLES).issubset(tables):
                return db_path

    if db_path.exists():
        db_path.unlink()

    structured_dir = data_pack_dir / "structured"
    with sqlite3.connect(db_path) as conn:
        for table in CSV_TABLES:
            csv_path = structured_dir / f"{table}.csv"
            with open(csv_path, encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                cols = reader.fieldnames or []
                col_defs = ", ".join(f'"{c}" {_infer_col_type(c)}' for c in cols)
                conn.execute(f'CREATE TABLE "{table}" ({col_defs})')
                placeholders = ", ".join("?" for _ in cols)
                col_list = ", ".join(f'"{c}"' for c in cols)
                rows = [
                    tuple(_cast_val(c, row.get(c, "")) for c in cols) for row in reader
                ]
                if rows:
                    conn.executemany(
                        f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders})',
                        rows,
                    )

        # Create indexes for fast RBAC and analytical queries
        conn.execute("CREATE INDEX idx_farmers_id ON farmers(farmer_id)")
        conn.execute("CREATE INDEX idx_farmers_district ON farmers(district)")
        conn.execute("CREATE INDEX idx_mandi_date ON mandi_prices(date, mandi, commodity)")
        conn.execute("CREATE INDEX idx_orders_farmer ON orders(farmer_id)")
        conn.execute("CREATE INDEX idx_loans_farmer ON loans(farmer_id)")
        conn.execute("CREATE INDEX idx_ledger_farmer ON ledger(farmer_id, date)")
        conn.execute("CREATE INDEX idx_claims_farmer ON insurance_claims(farmer_id)")

        # Escalations table for expert hand-offs
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS escalations (
                ticket_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                asked_as TEXT NOT NULL,
                farmer_id TEXT,
                district TEXT,
                domain TEXT NOT NULL,
                language TEXT NOT NULL,
                question_masked TEXT NOT NULL,
                reason TEXT NOT NULL,
                assigned_expert_id TEXT,
                assigned_field_officer_id TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                resolution_note TEXT,
                resolved_by TEXT,
                resolved_at TEXT
            )
            """
        )
        conn.commit()
    return db_path


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Return a SQLite connection with Row factory."""
    init_database(db_path=db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def query_all(
    sql: str, params: tuple[Any, ...] = (), db_path: Path = DB_PATH
) -> list[dict[str, Any]]:
    """Run a read query and return list of dicts."""
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(
    sql: str, params: tuple[Any, ...] = (), db_path: Path = DB_PATH
) -> dict[str, Any] | None:
    """Run a read query and return a single dict or None."""
    with get_connection(db_path) as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def execute_write(
    sql: str, params: tuple[Any, ...] = (), db_path: Path = DB_PATH
) -> None:
    """Execute an INSERT/UPDATE statement."""
    with get_connection(db_path) as conn:
        conn.execute(sql, params)
        conn.commit()
