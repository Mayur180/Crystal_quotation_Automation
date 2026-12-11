# ============================================================
# CRYSTAL / ARMATECH ASSOCIATES
# SALES REGISTER SERVICE
#
# Builds a sales register from the Crystal quotation book:
#   - one row per quotation / proforma document
#   - customer-wise totals
#   - product-wise totals, ranked by units sold
#
# Revisions are de-duplicated: CRY/26-27/076-R2 replaces 076 and
# 076-R1, so a revised quote is not counted twice.
# ============================================================

import csv
import re
from datetime import date

from app.services.monthly_report_service import parse_date

_REVISION_RE = re.compile(r"^(.*?)-R(\d+)$", re.IGNORECASE)
_CRYSTAL_RE = re.compile(r"^(CRY|PI)/", re.IGNORECASE)

DOC_TYPES = ("All", "Quotation", "Proforma")


# ------------------------------------------------------------
# helpers
# ------------------------------------------------------------

def _text(v):
    return "" if v is None else str(v).strip()


def _to_float(v):
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip() or 0)
    except Exception:
        return 0.0


def split_base(number):
    """('CRY/26-27/076-R2', 2) -> ('CRY/26-27/076', 2)."""
    text = _text(number).upper()
    try:
        from app.services.quotation_number_service import split_revision
        return split_revision(text)
    except Exception:
        pass
    match = _REVISION_RE.match(text)
    if match:
        try:
            return match.group(1), int(match.group(2))
        except ValueError:
            pass
    return text, 0


def _doc_type_of(record):
    if str(record.get("doc_type") or "").strip().lower().startswith("prof"):
        return "Proforma"
    number = _text(record.get("quotation_number")).upper()
    return "Proforma" if number.startswith("PI/") else "Quotation"


# ------------------------------------------------------------
# records
# ------------------------------------------------------------

def _load_quotations():
    try:
        from app.services.quotation_history_service import fetch_quotations_merged
        from app.services.paths import get_active_module
        records = fetch_quotations_merged(
            limit=1000000, module=get_active_module(), silent=True) or []
    except Exception:
        try:
            from app.services.quotation_history_service import load_local_quotations
            records = load_local_quotations() or []
        except Exception:
            records = []
    return [r for r in records if isinstance(r, dict)]


def latest_documents(records=None):
    """Crystal documents only, one per base number (highest revision)."""
    if records is None:
        records = _load_quotations()

    best = {}
    for record in records:
        number = _text(record.get("quotation_number"))
        if not number or not _CRYSTAL_RE.match(number.upper()):
            continue
        base, revision = split_base(number)
        current = best.get(base)
        if current is None or revision > current[0]:
            best[base] = (revision, record)
    return [record for _rev, record in best.values()]


def _doc_items(record):
    """Line items with a usable model, quantity and line value."""
    rows = []
    for raw in (record.get("items") or []):
        if not isinstance(raw, dict):
            continue
        model = _text(raw.get("model") or raw.get("product_name") or raw.get("name"))
        qty = _to_float(raw.get("qty") if raw.get("qty") is not None
                        else raw.get("quantity"))
        if qty <= 0:
            qty = 1.0
        value = _to_float(raw.get("total"))
        if value <= 0:
            price = _to_float(raw.get("price") if raw.get("price") is not None
                              else raw.get("unit_price"))
            value = max(0.0, price * qty - _to_float(raw.get("discount")))
        rows.append({
            "model": model or "(not specified)",
            "qty": qty,
            "value": value,
        })
    return rows


def _doc_units(record, items):
    if items:
        return sum(item["qty"] for item in items)
    qty = _to_float(record.get("machine_qty"))
    return qty if qty > 0 else 1.0


def _fmt_qty(value):
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


# ------------------------------------------------------------
# aggregation
# ------------------------------------------------------------

def build_sales_register(from_date=None, to_date=None,
                         doc_type="All", search=""):
    """Return rows, totals, customer-wise and product-wise summaries."""
    documents = latest_documents()
    needle = _text(search).lower()
    want = _text(doc_type) or "All"

    rows = []
    for record in documents:
        kind = _doc_type_of(record)
        if want != "All" and kind != want:
            continue

        when = parse_date(record.get("date"))
        if when is not None:
            if from_date and when < from_date:
                continue
            if to_date and when > to_date:
                continue
        elif from_date or to_date:
            continue

        customer = (_text(record.get("customer_company"))
                    or _text(record.get("customer_name")) or "(unknown)")
        number = _text(record.get("quotation_number"))
        items = _doc_items(record)
        units = _doc_units(record, items)
        value = _to_float(record.get("grand_total"))

        if needle:
            haystack = " ".join([
                number, customer,
                _text(record.get("customer_name")),
                _text(record.get("model")),
                " ".join(item["model"] for item in items),
            ]).lower()
            if needle not in haystack:
                continue

        rows.append({
            "number": number,
            "date": record.get("date") or "—",
            "type": kind,
            "customer": customer,
            "items": len(items) if items else 1,
            "units": units,
            "value": value,
            "status": _text(record.get("status")) or "Draft",
            "_when": when,
            "_record": record,
            "_items": items,
        })

    rows.sort(
        key=lambda r: (r["_when"] or date.min, r["number"]),
        reverse=True,
    )

    customer_totals = {}
    product_totals = {}
    total_value = 0.0
    total_units = 0.0

    for row in rows:
        total_value += row["value"]
        total_units += row["units"]

        key = row["customer"].upper()
        entry = customer_totals.setdefault(
            key, {"name": row["customer"], "documents": 0,
                  "units": 0.0, "value": 0.0})
        entry["documents"] += 1
        entry["units"] += row["units"]
        entry["value"] += row["value"]

        items = row["_items"] or [{
            "model": (_text(row["_record"].get("model")) or "(not specified)"),
            "qty": _doc_units(row["_record"], []),
            "value": _to_float(row["_record"].get("machine_price")
                               or row["_record"].get("grand_total")),
        }]
        for item in items:
            pkey = item["model"].upper()
            entry = product_totals.setdefault(
                pkey, {"name": item["model"], "units": 0.0,
                       "value": 0.0, "docs": set()})
            entry["units"] += item["qty"]
            entry["value"] += item["value"]
            entry["docs"].add(row["number"])

    by_customer = sorted(
        customer_totals.values(),
        key=lambda c: (-c["value"], c["name"].lower()),
    )
    for entry in by_customer:
        entry["share"] = (entry["value"] / total_value * 100) if total_value else 0.0

    by_product = sorted(
        product_totals.values(),
        key=lambda p: (-p["units"], -p["value"], p["name"].lower()),
    )
    product_value = sum(p["value"] for p in by_product)
    for entry in by_product:
        entry["documents"] = len(entry.pop("docs"))
        entry["share"] = (entry["value"] / product_value * 100) if product_value else 0.0

    return {
        "from": from_date.isoformat() if from_date else "",
        "to": to_date.isoformat() if to_date else "",
        "doc_type": want,
        "search": needle,
        "rows": rows,
        "totals": {
            "documents": len(rows),
            "value": total_value,
            "customers": len(customer_totals),
            "units": total_units,
        },
        "by_customer": by_customer,
        "by_product": by_product,
    }


# ------------------------------------------------------------
# exports
# ------------------------------------------------------------

def _plain(text):
    return ("" if text is None else str(text)).replace("₹", "Rs.")


def export_csv(filepath, from_date=None, to_date=None,
               doc_type="All", search=""):
    data = build_sales_register(
        from_date=from_date, to_date=to_date,
        doc_type=doc_type, search=search)

    with open(filepath, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)

        writer.writerow(["Sales Register"])
        writer.writerow(["From", data["from"] or "(all)"])
        writer.writerow(["To", data["to"] or "(all)"])
        writer.writerow(["Document type", data["doc_type"]])
        if data["search"]:
            writer.writerow(["Search", data["search"]])
        writer.writerow([])

        writer.writerow(["Documents", data["totals"]["documents"],
                         "Total value", f"{data['totals']['value']:.2f}",
                         "Customers", data["totals"]["customers"],
                         "Units", _fmt_qty(data["totals"]["units"])])
        writer.writerow([])

        writer.writerow(["Register"])
        writer.writerow(["Date", "Number", "Type", "Customer",
                         "Items", "Qty", "Value", "Status"])
        for row in data["rows"]:
            writer.writerow([
                _plain(row["date"]), row["number"], row["type"],
                row["customer"], row["items"], _fmt_qty(row["units"]),
                f"{row['value']:.2f}", row["status"],
            ])
        writer.writerow([])

        writer.writerow(["By customer"])
        writer.writerow(["Customer", "Documents", "Units", "Value", "Share %"])
        for entry in data["by_customer"]:
            writer.writerow([
                entry["name"], entry["documents"], _fmt_qty(entry["units"]),
                f"{entry['value']:.2f}", f"{entry['share']:.1f}",
            ])
        writer.writerow([])

        writer.writerow(["By product (units sold)"])
        writer.writerow(["Product", "Units", "Documents", "Value", "Share %"])
        for entry in data["by_product"]:
            writer.writerow([
                entry["name"], _fmt_qty(entry["units"]), entry["documents"],
                f"{entry['value']:.2f}", f"{entry['share']:.1f}",
            ])

    return True


def export_pdf(filepath, from_date=None, to_date=None,
               doc_type="All", search=""):
    from fpdf import FPDF

    data = build_sales_register(
        from_date=from_date, to_date=to_date,
        doc_type=doc_type, search=search)

    def clean(s):
        s = _plain(s)
        return (s.replace("—", "-").replace("–", "-").replace("·", "-")
                 .encode("latin-1", "replace").decode("latin-1"))

    if data["from"] or data["to"]:
        period = f"{data['from'] or 'start'} to {data['to'] or 'today'}"
    else:
        period = "All time"
    if data["doc_type"] != "All":
        period += f"  |  {data['doc_type']}"

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    def heading(text):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 7, clean(text), ln=1)

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, "Sales Register", ln=1)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, clean(f"Period: {period}"), ln=1)
    pdf.cell(0, 5, clean(
        f"Documents: {data['totals']['documents']}    "
        f"Value: Rs. {data['totals']['value']:.2f}    "
        f"Customers: {data['totals']['customers']}    "
        f"Units: {_fmt_qty(data['totals']['units'])}"), ln=1)

    heading("Register")
    widths = (20, 40, 20, 58, 12, 12, 26, 18)
    headers = ("Date", "Number", "Type", "Customer", "Lines", "Qty", "Value", "Status")
    pdf.set_font("Helvetica", "B", 8)
    for width, title in zip(widths, headers):
        pdf.cell(width, 6, title, border="B",
                 align="R" if title in ("Qty", "Value") else "L")
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for row in data["rows"]:
        values = (
            row["date"], row["number"], row["type"],
            row["customer"][:38], str(row["items"]),
            _fmt_qty(row["units"]), f"{row['value']:.2f}", row["status"],
        )
        for width, value in zip(widths, values):
            pdf.cell(width, 5, clean(value), align="R" if value in
                     (_fmt_qty(row["units"]), f"{row['value']:.2f}") else "L")
        pdf.ln()

    heading("By customer")
    pdf.set_font("Helvetica", "B", 8)
    for width, title in ((86, "Customer"), (22, "Documents"),
                         (20, "Units"), (32, "Value"), (20, "Share %")):
        pdf.cell(width, 6, title, border="B",
                 align="R" if title != "Customer" else "L")
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for entry in data["by_customer"]:
        pdf.cell(86, 5, clean(entry["name"][:52]))
        pdf.cell(22, 5, str(entry["documents"]), align="R")
        pdf.cell(20, 5, _fmt_qty(entry["units"]), align="R")
        pdf.cell(32, 5, f"{entry['value']:.2f}", align="R")
        pdf.cell(20, 5, f"{entry['share']:.1f}", align="R")
        pdf.ln()

    heading("By product - ranked by units sold")
    pdf.set_font("Helvetica", "B", 8)
    for width, title in ((86, "Product"), (20, "Units"),
                         (22, "Documents"), (32, "Value"), (20, "Share %")):
        pdf.cell(width, 6, title, border="B",
                 align="R" if title != "Product" else "L")
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for entry in data["by_product"]:
        pdf.cell(86, 5, clean(entry["name"][:52]))
        pdf.cell(20, 5, _fmt_qty(entry["units"]), align="R")
        pdf.cell(22, 5, str(entry["documents"]), align="R")
        pdf.cell(32, 5, f"{entry['value']:.2f}", align="R")
        pdf.cell(20, 5, f"{entry['share']:.1f}", align="R")
        pdf.ln()

    pdf.output(filepath)
    return True
