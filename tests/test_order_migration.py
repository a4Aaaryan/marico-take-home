import sqlite3
import pytest

from app.database import connection, import_workbook
from app.order_schema import migrate_orders


def test_runtime_requires_imported_foundation(tmp_path):
    path=tmp_path/'empty.sqlite3'
    with pytest.raises(ValueError,match='Stage 1'):
        migrate_orders(path)


def test_unknown_runtime_version_does_not_modify_records(workbook,tmp_path):
    path=tmp_path/'unknown.sqlite3'
    import_workbook(workbook,path)
    with connection(path) as conn:
        conn.execute("INSERT INTO metadata VALUES ('runtime_schema_version','999')")
        conn.commit()
    with pytest.raises(ValueError,match='explicit migration'):
        migrate_orders(path)
    with connection(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM retailers').fetchone()[0]==100


def test_migration_ddl_failure_is_atomic(workbook,tmp_path):
    path=tmp_path/'conflict.sqlite3'
    import_workbook(workbook,path)
    with connection(path) as conn:
        conn.execute('CREATE TABLE order_lines (unrelated_column TEXT)')
    with pytest.raises(sqlite3.OperationalError):
        migrate_orders(path)
    with connection(path) as conn:
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert 'sessions' not in tables and 'orders' not in tables
        assert conn.execute("SELECT value FROM metadata WHERE key='runtime_schema_version'").fetchone() is None
        assert conn.execute('SELECT COUNT(*) FROM retailers').fetchone()[0]==100
