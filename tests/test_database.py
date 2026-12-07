import hashlib
import sqlite3
from pathlib import Path
import pytest

from app.database import SCHEMA, connection, import_workbook
from app.workbook import paise
from tests.test_workbook import altered_zip


def test_import_preserves_values_and_maps_correct_distributor(workbook, source, tmp_path):
    database=tmp_path/'test.sqlite3'
    before=hashlib.sha256(workbook.read_bytes()).hexdigest()
    assert import_workbook(workbook,database)['import_status']=='created'
    with connection(database) as conn:
        assert conn.execute('PRAGMA foreign_keys').fetchone()[0]==1
        for table,total in [('retailers',100),('products',20),('purchase_history',1000),('inventory',200),('preferences',100),('call_scenarios',19)]:
            assert conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==total
        for row in source[0]['Product_Master']:
            got=conn.execute('SELECT * FROM products WHERE sku_id=?',(row['SKU_ID'],)).fetchone()
            assert got['billing_price_paise']==paise(row['Distributor_Billing_Price_INR'])
            assert got['pack_size']==row['Pack_Size']
        stock=conn.execute('SELECT i.available_units FROM retailers r JOIN inventory i ON r.distributor_id=i.distributor_id WHERE r.retailer_id=? AND i.sku_id=?',('R063','P001')).fetchone()
        assert stock[0]==26
        assert conn.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert hashlib.sha256(workbook.read_bytes()).hexdigest()==before


def test_reimport_never_replenishes_reserved_stock_or_resets_preferences(workbook,tmp_path):
    path=tmp_path/'test.sqlite3'
    import_workbook(workbook,path)
    with connection(path) as conn:
        conn.execute("UPDATE inventory SET available_units=11 WHERE distributor_id='D007' AND sku_id='P001'")
        conn.execute("UPDATE preferences SET do_not_call=1 WHERE retailer_id='R063'")
        conn.commit()
    assert import_workbook(workbook,path)['import_status']=='unchanged'
    with connection(path) as conn:
        assert conn.execute("SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'").fetchone()[0]==11
        assert conn.execute("SELECT do_not_call FROM preferences WHERE retailer_id='R063'").fetchone()[0]==1


def test_changed_source_requires_new_database(workbook,tmp_path):
    path=tmp_path/'test.sqlite3'; modified=tmp_path/'changed.xlsx'
    import_workbook(workbook,path)
    altered_zip(workbook,modified,'xl/sharedStrings.xml',lambda b:b.replace(b'SYNTHETIC DATA PACK',b'SYNTHETIC DATA PACK REVISION',1))
    with pytest.raises(ValueError,match='different workbook'):
        import_workbook(modified,path)
    with connection(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM retailers').fetchone()[0]==100


def test_mid_import_failure_rolls_back_all_imported_records(workbook,tmp_path):
    path=tmp_path/'test.sqlite3'
    with connection(path) as conn:
        conn.executescript(SCHEMA)
        conn.execute("CREATE TRIGGER reject_inventory BEFORE INSERT ON inventory BEGIN SELECT RAISE(ABORT,'simulated disk/write failure'); END")
    with pytest.raises(sqlite3.IntegrityError,match='simulated'):
        import_workbook(workbook,path)
    with connection(path) as conn:
        for table in ['retailers','products','purchase_history','metadata']:
            assert conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==0


def test_database_rejects_negative_inventory_and_orphan_history(workbook,tmp_path):
    path=tmp_path/'test.sqlite3'
    import_workbook(workbook,path)
    with connection(path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE inventory SET available_units=-1 WHERE distributor_id='D007' AND sku_id='P001'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE purchase_history SET retailer_id='R999' WHERE transaction_id='T00001'")


def test_schema_version_requires_explicit_migration(workbook,tmp_path):
    path=tmp_path/'test.sqlite3'
    import_workbook(workbook,path)
    with connection(path) as conn:
        conn.execute("UPDATE metadata SET value='unknown-version' WHERE key='schema_version'")
        conn.commit()
    with pytest.raises(ValueError,match='explicit migration'):
        import_workbook(workbook,path)
    with connection(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM retailers').fetchone()[0]==100
