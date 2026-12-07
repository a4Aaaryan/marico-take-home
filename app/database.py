"""Stage 1 schema and atomic, non-destructive workbook import.

Runtime order tables are reserved for later stages. Initial stock is immutable;
available-to-promise units will be reserved by the future order service.
"""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from app.workbook import integer, json_text, paise, profile_workbook

SCHEMA_VERSION = "1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS retailers (
 retailer_id TEXT PRIMARY KEY, name TEXT NOT NULL, distributor_id TEXT NOT NULL,
 contact_id TEXT NOT NULL UNIQUE, language TEXT NOT NULL, data_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products (
 sku_id TEXT PRIMARY KEY, brand TEXT NOT NULL, name TEXT NOT NULL, pack_size TEXT NOT NULL,
 selling_unit TEXT NOT NULL, billing_price_paise INTEGER NOT NULL CHECK(billing_price_paise>0),
 mrp_paise INTEGER NOT NULL CHECK(mrp_paise>=billing_price_paise),
 moq_units INTEGER NOT NULL CHECK(moq_units>0), data_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS purchase_history (
 transaction_id TEXT PRIMARY KEY, retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
 sku_id TEXT NOT NULL REFERENCES products(sku_id), order_date TEXT NOT NULL,
 last_quantity INTEGER NOT NULL CHECK(last_quantity>0),
 previous_quantity INTEGER NOT NULL CHECK(previous_quantity>0),
 average_monthly_quantity INTEGER NOT NULL CHECK(average_monthly_quantity>0),
 source_days_since_order INTEGER NOT NULL CHECK(source_days_since_order>=0),
 UNIQUE(retailer_id, sku_id));
CREATE TABLE IF NOT EXISTS inventory (
 distributor_id TEXT NOT NULL, sku_id TEXT NOT NULL REFERENCES products(sku_id),
 source_units INTEGER NOT NULL CHECK(source_units>=0),
 available_units INTEGER NOT NULL CHECK(available_units>=0 AND available_units<=source_units),
 stock_status TEXT NOT NULL, snapshot_date TEXT NOT NULL,
 PRIMARY KEY(distributor_id, sku_id));
CREATE TABLE IF NOT EXISTS preferences (
 retailer_id TEXT PRIMARY KEY REFERENCES retailers(retailer_id),
 calling_window TEXT NOT NULL, language TEXT NOT NULL, preferred_brands TEXT NOT NULL,
 frequency_days INTEGER NOT NULL CHECK(frequency_days>0),
 typical_order_value_paise INTEGER NOT NULL CHECK(typical_order_value_paise>=0),
 cross_sell_hint TEXT NOT NULL, do_not_call INTEGER NOT NULL CHECK(do_not_call IN (0,1)));
CREATE TABLE IF NOT EXISTS call_scenarios (
 scenario_id TEXT PRIMARY KEY, name TEXT NOT NULL, setup TEXT NOT NULL,
 expected_behaviour TEXT NOT NULL, pass_criteria TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS history_retailer_date ON purchase_history(retailer_id, order_date);
CREATE INDEX IF NOT EXISTS retailer_distributor ON retailers(distributor_id);
"""


@contextmanager
def connection(path: str | Path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
    finally:
        conn.close()


def import_workbook(workbook: str | Path, database: str | Path) -> dict:
    """Initialise an empty DB, or no-op on identical source; never reset live state."""
    data, report = profile_workbook(workbook)
    destination = Path(database)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with connection(destination) as conn:
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        try:
            previous = conn.execute("SELECT value FROM metadata WHERE key='workbook_sha256'").fetchone()
            if previous:
                version = conn.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
                if not version or version["value"] != SCHEMA_VERSION:
                    raise ValueError("Database schema version differs; an explicit migration is required. Live state was not reset.")
                if previous["value"] != report["workbook_sha256"]:
                    raise ValueError("Database already contains a different workbook; use a new database path. Live state was not reset.")
                conn.rollback()
                return {**report, "import_status": "unchanged"}
            if conn.execute("SELECT COUNT(*) FROM retailers").fetchone()[0]:
                raise ValueError("Refusing import into a populated database without source provenance")
            for row in data["Retailer_Master"]:
                conn.execute("INSERT INTO retailers VALUES (?,?,?,?,?,?)", (row["Retailer_ID"],row["Retailer_Name"],row["Distributor_ID"],row["Synthetic_Contact_ID"],row["Preferred_Language"],json_text(row)))
            for row in data["Product_Master"]:
                conn.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?,?,?)", (row["SKU_ID"],row["Brand"],row["Product_Name"],row["Pack_Size"],row["Selling_Unit"],paise(row["Distributor_Billing_Price_INR"]),paise(row["MRP_INR"]),integer(row["MOQ_Units"],"MOQ",1),json_text(row)))
            for row in data["Purchase_History"]:
                conn.execute("INSERT INTO purchase_history VALUES (?,?,?,?,?,?,?,?)", (row["Transaction_ID"],row["Retailer_ID"],row["SKU_ID"],row["Order_Date"],integer(row["Last_Order_Quantity_Units"],"last",1),integer(row["Previous_Order_Quantity_Units"],"previous",1),integer(row["Average_Monthly_Quantity_Units"],"monthly",1),integer(row["Days_Since_Last_Order"],"days")))
            for row in data["Distributor_Inventory"]:
                units=integer(row["Available_Stock_Units"],"stock")
                conn.execute("INSERT INTO inventory VALUES (?,?,?,?,?,?)", (row["Distributor_ID"],row["SKU_ID"],units,units,row["Stock_Status"],row["Last_Updated"]))
            for row in data["Retailer_Preferences"]:
                conn.execute("INSERT INTO preferences VALUES (?,?,?,?,?,?,?,?)", (row["Retailer_ID"],row["Preferred_Calling_Window"],row["Preferred_Language"],row["Preferred_Brands"],integer(row["Purchase_Frequency_Days"],"cadence",1),paise(row["Typical_Order_Value_INR"]),row["Cross_Sell_Opportunity"],int(row["Do_Not_Call_Flag"]=="Yes")))
            for row in data["Call_Scenarios"]:
                conn.execute("INSERT INTO call_scenarios VALUES (?,?,?,?,?)", (row["Scenario_ID"],row["Scenario_Name"],row["Retailer_Statement_or_Setup"],row["Expected_Agent_Behaviour"],row["Pass_Criteria"]))
            for key, value in {"schema_version":SCHEMA_VERSION,"workbook_sha256":report["workbook_sha256"],"snapshot_date":report["snapshot_date"]}.items():
                conn.execute("INSERT INTO metadata VALUES (?,?)",(key,value))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {**report, "import_status": "created"}
