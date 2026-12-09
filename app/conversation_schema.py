"""Additive conversation schema; does not change Stage 1/2 schema versions."""
from pathlib import Path

from app.database import connection
from app.order_schema import migrate_orders
from app.languages import LANGUAGES

SESSION_TABLE = """CREATE TABLE {table} (
        session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
        language TEXT NOT NULL CHECK(language IN ({languages})),
        pending_json TEXT,
        clarification_failures INTEGER NOT NULL DEFAULT 0,
        offered_sku TEXT REFERENCES products(sku_id),
        initial_language TEXT,
        detected_language TEXT,
        language_probability REAL,
        language_events_json TEXT NOT NULL DEFAULT '[]')"""


def session_table(name):
    return SESSION_TABLE.format(table=name,languages=','.join("'"+name+"'" for name in LANGUAGES))

STATEMENTS = [
    session_table('conversation_sessions'),
    """CREATE TABLE conversation_turns (
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        input_id TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('processing','complete')),
        response_json TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY(session_id,input_id))""",
    """CREATE TABLE callbacks (
        callback_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        due_at TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','cancelled')),
        consent_outside_window INTEGER NOT NULL CHECK(consent_outside_window IN (0,1)),
        source_input_id TEXT NOT NULL,
        confirmed_at TEXT NOT NULL)""",
    """CREATE TABLE escalations (
        ticket_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        kind TEXT NOT NULL,
        detail TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status='simulated_open'),
        created_at TEXT NOT NULL)""",
    """CREATE TABLE insights (
        insight_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        detail TEXT NOT NULL,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE call_outcomes (
        session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
        kind TEXT NOT NULL,
        detail_json TEXT NOT NULL,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE recommendation_rejections (
        retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
        sku_id TEXT NOT NULL REFERENCES products(sku_id),
        source_session TEXT NOT NULL REFERENCES sessions(session_id),
        expires_at TEXT NOT NULL,
        PRIMARY KEY(retailer_id,sku_id))""",
]


def migrate_conversations(database: str | Path) -> str:
    migrate_orders(database)
    with connection(database) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            version=conn.execute("SELECT value FROM metadata WHERE key='conversation_schema_version'").fetchone()
            if version:
                if version['value']=='4':
                    conn.rollback()
                    return 'unchanged'
                if version['value']!='3':
                    raise ValueError('Unknown conversation schema; explicit migration required')
                # No table references conversation_sessions: sessions is the
                # authoritative parent. Rebuild only this restrictive child.
                conn.execute(session_table('conversation_sessions_v4'))
                conn.execute('''INSERT INTO conversation_sessions_v4
                    (session_id,language,pending_json,clarification_failures,offered_sku,initial_language)
                    SELECT session_id,language,pending_json,clarification_failures,offered_sku,language
                    FROM conversation_sessions''')
                conn.execute('DROP TABLE conversation_sessions')
                conn.execute('ALTER TABLE conversation_sessions_v4 RENAME TO conversation_sessions')
                conn.execute("UPDATE metadata SET value='4' WHERE key='conversation_schema_version'")
                if conn.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('Conversation migration failed foreign-key integrity check')
                conn.commit()
                return 'migrated'
            for statement in STATEMENTS:
                conn.execute(statement)
            conn.execute("INSERT INTO metadata VALUES ('conversation_schema_version','4')")
            conn.commit()
            return 'created'
        except Exception:
            conn.rollback()
            raise
