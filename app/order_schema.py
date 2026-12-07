"""Additive runtime migration; the Stage 1 source schema stays at version 1."""
import sqlite3
from pathlib import Path

from app.database import SCHEMA_VERSION, connection

RUNTIME_VERSION = "2"
STATEMENTS = [
    """CREATE TABLE sessions (
        session_id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        distributor_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('IDENTITY','PERMISSION','DISCOVERY','SUMMARY_PLAYING','AWAITING_CONFIRMATION','CLOSED')),
        verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),
        permission INTEGER NOT NULL DEFAULT 0 CHECK(permission IN (0,1)),
        generation INTEGER NOT NULL DEFAULT 0 CHECK(generation>=0),
        summary_json TEXT,
        summary_completed_at TEXT,
        created_at TEXT NOT NULL,
        closed_reason TEXT)""",
    """CREATE TABLE drafts (
        session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
        version INTEGER NOT NULL DEFAULT 0 CHECK(version>=0))""",
    """CREATE TABLE draft_lines (
        session_id TEXT NOT NULL REFERENCES drafts(session_id),
        sku_id TEXT NOT NULL REFERENCES products(sku_id),
        quantity INTEGER NOT NULL CHECK(quantity>0),
        unit_price_paise INTEGER NOT NULL CHECK(unit_price_paise>0),
        PRIMARY KEY(session_id,sku_id))""",
    """CREATE TABLE orders (
        order_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        draft_version INTEGER NOT NULL CHECK(draft_version>0),
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        distributor_id TEXT NOT NULL,
        total_paise INTEGER NOT NULL CHECK(total_paise>0),
        status TEXT NOT NULL CHECK(status='reserved'),
        confirmation_status TEXT NOT NULL CHECK(confirmation_status='confirmed'),
        summary_json TEXT NOT NULL,
        confirmation_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE(session_id,draft_version))""",
    """CREATE TABLE order_lines (
        order_id TEXT NOT NULL REFERENCES orders(order_id),
        sku_id TEXT NOT NULL REFERENCES products(sku_id),
        product_name TEXT NOT NULL,
        pack_size TEXT NOT NULL,
        selling_unit TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity>0),
        unit_price_paise INTEGER NOT NULL CHECK(unit_price_paise>0),
        line_total_paise INTEGER NOT NULL CHECK(line_total_paise=quantity*unit_price_paise),
        PRIMARY KEY(order_id,sku_id))""",
    """CREATE TABLE audit_events (
        event_id INTEGER PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE confirmation_inputs (
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        input_id TEXT NOT NULL,
        playback_json TEXT NOT NULL,
        received_at TEXT NOT NULL,
        PRIMARY KEY(session_id,input_id))""",
    "CREATE INDEX order_retailer_date ON orders(retailer_id,created_at)",
    "CREATE INDEX audit_session ON audit_events(session_id,event_id)",
]


def migrate_orders(database: str | Path) -> str:
    """All DDL and migration metadata commit together; no implicit executescript commit."""
    with connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            try:
                source = conn.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
            except sqlite3.OperationalError:
                raise ValueError("Import the Stage 1 workbook before migrating orders") from None
            if not source or source["value"] != SCHEMA_VERSION:
                raise ValueError("Unsupported source schema; Stage 1 import is required")
            provenance = conn.execute("SELECT value FROM metadata WHERE key='workbook_sha256'").fetchone()
            if not provenance:
                raise ValueError("Source workbook provenance is required")
            version = conn.execute("SELECT value FROM metadata WHERE key='runtime_schema_version'").fetchone()
            if version:
                if version["value"] != RUNTIME_VERSION:
                    raise ValueError("Unknown runtime schema; explicit migration required")
                conn.rollback()
                return "unchanged"
            for statement in STATEMENTS:
                conn.execute(statement)
            conn.execute("INSERT INTO metadata VALUES ('runtime_schema_version',?)", (RUNTIME_VERSION,))
            conn.commit()
            return "created"
        except Exception:
            conn.rollback()
            raise
