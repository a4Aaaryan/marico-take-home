"""Read and validate the supplied XLSX using only the Python standard library.

Workbook relationship IDs and cell coordinates are respected. Sparse cells must not
silently shift columns. Formulas are rejected: imported facts must be literal data.
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"s": MAIN}
HEADERS = {
    "Retailer_Master": ["Retailer_ID", "Retailer_Name", "City", "State", "Preferred_Language", "Outlet_Type", "Retailer_Segment", "Distributor_ID", "Synthetic_Contact_ID", "Estimated_Monthly_Sales_INR"],
    "Product_Master": ["SKU_ID", "Brand", "Product_Name", "Pack_Size", "Category", "MRP_INR", "Distributor_Billing_Price_INR", "Selling_Unit", "MOQ_Units"],
    "Purchase_History": ["Transaction_ID", "Retailer_ID", "SKU_ID", "Order_Date", "Last_Order_Quantity_Units", "Previous_Order_Quantity_Units", "Average_Monthly_Quantity_Units", "Days_Since_Last_Order"],
    "Distributor_Inventory": ["Distributor_ID", "SKU_ID", "Available_Stock_Units", "Stock_Status", "Last_Updated"],
    "Retailer_Preferences": ["Retailer_ID", "Preferred_Calling_Window", "Preferred_Language", "Preferred_Brands", "Purchase_Frequency_Days", "Typical_Order_Value_INR", "Cross_Sell_Opportunity", "Do_Not_Call_Flag"],
    "Call_Scenarios": ["Scenario_ID", "Scenario_Name", "Retailer_Statement_or_Setup", "Expected_Agent_Behaviour", "Pass_Criteria"],
}


class WorkbookError(ValueError):
    pass


def _column(cell_ref: str) -> int:
    letters = "".join(c for c in cell_ref if c.isalpha())
    value = 0
    for c in letters:
        value = value * 26 + ord(c.upper()) - ord("A") + 1
    return value - 1


def read_workbook(path: str | Path) -> dict[str, list[dict]]:
    """Read named sheets using OOXML relationships, not assumed sheet ordering."""
    result = {}
    with ZipFile(path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            strings = ["".join(t.text or "" for t in si.iter(f"{{{MAIN}}}t")) for si in root]
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {r.attrib["Id"]: r.attrib["Target"] for r in relationships if r.get("TargetMode") != "External"}
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        for sheet in workbook.findall("s:sheets/s:sheet", NS):
            name = sheet.attrib["name"]
            target = targets[sheet.attrib[f"{{{REL}}}id"]]
            location = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target))
            if not location.startswith("xl/") or ".." in location.split("/"):
                raise WorkbookError("Invalid sheet relationship")
            root = ET.fromstring(archive.read(location))
            rows = []
            for row in root.findall("s:sheetData/s:row", NS):
                cells = {}
                for cell in row.findall("s:c", NS):
                    if cell.find("s:f", NS) is not None:
                        raise WorkbookError(f"Formula is not an authoritative input: {name}!{cell.get('r')}")
                    value = cell.findtext("s:v", default="", namespaces=NS)
                    if cell.get("t") == "s":
                        value = strings[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.iter(f"{{{MAIN}}}t"))
                    cells[_column(cell.attrib["r"])] = value.strip()
                if any(cells.values()):
                    rows.append(cells)
            if name == "README":
                result[name] = [{"key": r.get(0, ""), "value": r.get(1, "")} for r in rows[1:]]
                continue
            if name not in HEADERS:
                continue
            headers = [rows[0].get(i, "") for i in range(len(HEADERS[name]))] if rows else []
            if headers != HEADERS[name]:
                raise WorkbookError(f"Unexpected schema in {name}: {headers}")
            result[name] = []
            for row in rows[1:]:
                if any(i >= len(headers) and value for i, value in row.items()):
                    raise WorkbookError(f"Unexpected populated column in {name}")
                result[name].append({header: row.get(i, "") for i, header in enumerate(headers)})
    missing = set(HEADERS) - result.keys()
    if missing:
        raise WorkbookError(f"Missing required sheets: {sorted(missing)}")
    return result


def integer(value: str | int, label: str, minimum: int = 0) -> int:
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number != number.to_integral_value() or number < minimum:
            raise ValueError
        return int(number)
    except (InvalidOperation, ValueError, OverflowError):
        raise WorkbookError(f"Invalid integer for {label}: {value!r}") from None


def paise(value: str, label: str = "price") -> int:
    try:
        number = Decimal(str(value)) * 100
        if not number.is_finite() or number < 0 or number != number.to_integral_value():
            raise ValueError
        return int(number)
    except (InvalidOperation, ValueError, OverflowError):
        raise WorkbookError(f"Invalid INR amount for {label}: {value!r}") from None


def _unique(rows: list[dict], fields: tuple[str, ...], label: str) -> None:
    keys = [tuple(row[field] for field in fields) for row in rows]
    if len(keys) != len(set(keys)):
        raise WorkbookError(f"Duplicate {label}: {fields}")


def validate_workbook(data: dict[str, list[dict]]) -> dict:
    """Validate relationships and values before any database writes occur."""
    for name, headers in HEADERS.items():
        if name not in data or not data[name]:
            raise WorkbookError(f"Empty or missing sheet: {name}")
        for row in data[name]:
            if any(row.get(h) in (None, "") for h in headers):
                raise WorkbookError(f"Missing required cell in {name}")
    r, p, h, stock, pref, scenarios = [data[n] for n in HEADERS]
    for rows, fields, name in [
        (r, ("Retailer_ID",), "retailer"), (r, ("Synthetic_Contact_ID",), "contact"),
        (p, ("SKU_ID",), "SKU"), (h, ("Transaction_ID",), "transaction"),
        (h, ("Retailer_ID", "SKU_ID"), "purchase summary"),
        (stock, ("Distributor_ID", "SKU_ID"), "inventory"),
        (pref, ("Retailer_ID",), "preference"), (scenarios, ("Scenario_ID",), "scenario"),
    ]:
        _unique(rows, fields, name)
    retailers = {x["Retailer_ID"]: x for x in r}
    skus = {x["SKU_ID"] for x in p}
    distributors = {x["Distributor_ID"] for x in r}
    if {x["Retailer_ID"] for x in pref} != set(retailers):
        raise WorkbookError("Every retailer requires exactly one preference record")
    for row in p:
        integer(row["MOQ_Units"], "MOQ", 1)
        billing = paise(row["Distributor_Billing_Price_INR"])
        if billing <= 0 or billing > paise(row["MRP_INR"]):
            raise WorkbookError("Invalid billing/MRP relationship")
    snapshot_dates = set()
    for row in h:
        if row["Retailer_ID"] not in retailers or row["SKU_ID"] not in skus:
            raise WorkbookError("Unknown purchase-history retailer/SKU")
        for col in ["Last_Order_Quantity_Units", "Previous_Order_Quantity_Units", "Average_Monthly_Quantity_Units"]:
            integer(row[col], col, 1)
        elapsed = integer(row["Days_Since_Last_Order"], "elapsed days")
        snapshot_dates.add(date.fromisoformat(row["Order_Date"]) + timedelta(days=elapsed))
    for row in stock:
        if row["Distributor_ID"] not in distributors or row["SKU_ID"] not in skus:
            raise WorkbookError("Unknown inventory distributor/SKU")
        units = integer(row["Available_Stock_Units"], "stock")
        if row["Stock_Status"] not in {"Available", "Low stock", "Out of stock"}:
            raise WorkbookError("Unknown stock status")
        if (units == 0) != (row["Stock_Status"] == "Out of stock"):
            raise WorkbookError("Stock status and quantity disagree")
        date.fromisoformat(row["Last_Updated"])
    expected_pairs = {(d, sku) for d in distributors for sku in skus}
    if {(x["Distributor_ID"], x["SKU_ID"]) for x in stock} != expected_pairs:
        raise WorkbookError("Incomplete distributor–SKU inventory coverage")
    for row in pref:
        if row["Preferred_Language"] != retailers[row["Retailer_ID"]]["Preferred_Language"]:
            raise WorkbookError("Conflicting retailer language")
        if row["Do_Not_Call_Flag"] not in {"Yes", "No"}:
            raise WorkbookError("Unknown do-not-call value")
        integer(row["Purchase_Frequency_Days"], "purchase frequency", 1)
        paise(row["Typical_Order_Value_INR"], "typical order value")
        try:
            start, end = row["Preferred_Calling_Window"].split("-")
            minutes = []
            for value in (start, end):
                hour, minute = map(int, value.split(":"))
                if not (0 <= hour < 24 and 0 <= minute < 60):
                    raise ValueError
                minutes.append(hour * 60 + minute)
            if minutes[0] >= minutes[1]:
                raise ValueError
        except ValueError:
            raise WorkbookError("Invalid calling window") from None
    inventory_dates = {date.fromisoformat(x["Last_Updated"]) for x in stock}
    if len(snapshot_dates) != 1 or snapshot_dates != inventory_dates:
        raise WorkbookError("History and inventory snapshot dates disagree")
    snapshot = next(iter(snapshot_dates))
    return {
        "row_counts": {name: len(rows) for name, rows in data.items()},
        "snapshot_date": str(snapshot),
        "distributors": len(distributors),
        "languages": dict(Counter(x["Preferred_Language"] for x in r)),
        "do_not_call_retailers": sorted(x["Retailer_ID"] for x in pref if x["Do_Not_Call_Flag"] == "Yes"),
        "calling_windows": dict(Counter(x["Preferred_Calling_Window"] for x in pref)),
        "inventory_status": dict(Counter(x["Stock_Status"] for x in stock)),
        "history_rows_per_retailer": dict(Counter(Counter(x["Retailer_ID"] for x in h).values())),
        "warnings": [
            "README states 100 inventory rows; supplied workbook contains 200.",
            "README states 20 scenarios; supplied workbook contains 19.",
            "Saffola Gold has both 1-litre and 5-litre SKUs; confirm units and any pack substitution.",
            "History is a retailer–SKU summary, not a complete sales time series.",
        ],
        "checks": {name: "passed" for name in ["required_schemas", "required_cells", "unique_keys", "foreign_keys", "complete_inventory", "nonnegative_stock", "positive_quantities_and_moq", "exact_money", "stock_status", "preference_consistency", "calling_windows", "snapshot_alignment"]},
    }


def profile_workbook(path: str | Path) -> tuple[dict[str, list[dict]], dict]:
    path = Path(path)
    data = read_workbook(path)
    report = validate_workbook(data)
    report["workbook_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    report["workbook_filename"] = path.name
    return data, report


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
