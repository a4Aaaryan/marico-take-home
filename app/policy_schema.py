"""Additive Stage 6 attempt/appointment ledger; source and orders stay intact."""
from app.database import connection
from app.conversation_schema import migrate_conversations


def migrate_policy(database):
    migrate_conversations(database)
    with connection(database) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            row=conn.execute("SELECT value FROM metadata WHERE key='policy_schema_version'").fetchone()
            if row:
                if row['value']!='6':
                    raise ValueError('Unknown policy schema; explicit migration required')
                conn.rollback()
                return 'unchanged'
            conn.execute('''CREATE TABLE outbound_attempts (
                attempt_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
                retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
                callback_id TEXT UNIQUE REFERENCES callbacks(callback_id),
                kind TEXT NOT NULL CHECK(kind IN ('unsolicited','callback','legacy')),
                created_at TEXT NOT NULL)''')
            conn.execute('CREATE INDEX attempts_retailer_date ON outbound_attempts(retailer_id,created_at)')
            conn.execute('CREATE INDEX outcomes_kind_date ON call_outcomes(kind,created_at)')
            # Conservatively count older persisted calls; never reset contact limits.
            has_mode=any(r['name']=='mode' for r in conn.execute('PRAGMA table_info(sessions)'))
            conn.execute("INSERT INTO outbound_attempts SELECT 'legacy-'||session_id,session_id,retailer_id,NULL,'legacy',created_at FROM sessions"+(" WHERE mode='outbound'" if has_mode else ''))
            conn.execute("INSERT INTO metadata VALUES ('policy_schema_version','6')")
            conn.commit()
            return 'created'
        except Exception:
            conn.rollback()
            raise
