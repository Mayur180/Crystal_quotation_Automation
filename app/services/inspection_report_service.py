"""
CRYSTAL / ARMATECH ASSOCIATES
INSPECTION REPORT SERVICE

Storage and defaults for the V Block and Parallel Block inspection reports.

A report is identified by (cat_no, item_sr_no): saving the same item again
replaces the stored record instead of adding a second one, so one item can
never produce two reports.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

REPORTS_FILE_NAME = "inspection_reports.json"
PROFILES_FILE_NAME = "inspection_profiles.json"

REPORT_TYPE = "V Block"
REPORT_TYPE_MAGNETIC = "Magnetic"

TYPE_MAGNETIC = "Magnetic"
TYPE_NON_MAGNETIC = "Non-Magnetic / Magnetic"
TYPE_PARALLEL = '"CRYSTAL" Hardened & Grounded Parallel Blocks'
TYPE_CHOICES = (TYPE_MAGNETIC, TYPE_NON_MAGNETIC, TYPE_PARALLEL)

KIND_VBLOCK_MAGNETIC = "VBlock-Magnetic"
KIND_VBLOCK_NONMAGNETIC = "VBlock-NonMagnetic"
KIND_PARALLEL = "ParallelBlocks"

UNIT_CHOICES = ("PAIR", "NOS")

DEFAULT_TOLERANCE = "0.005 mm"
DEFAULT_HARDNESS = "58 RC ± 2 RC"
DEFAULT_HARDNESS_NOTE = "(only on 'V' Groove)"

DEFAULT_TOLERANCE_NON_MAGNETIC = "± 0.003 mm"
DEFAULT_HARDNESS_NON_MAGNETIC = "55 RC ± 2 RC"

PARALLEL_HARDNESS = "55 to 60 RC"

# Printed on the parallel blocks stationery; dimension tolerances are left
# blank there (typed per order and remembered per model afterwards).
PARALLEL_CHECKS = (
    ("Hardness", PARALLEL_HARDNESS),
    ("Width", ""),
    ("Thickness", ""),
    ("Length", ""),
    ("Parallelity of Width (B)", ""),
    ("Parallelity of Thickness (A)", ""),
    ("Squareness of A to B", ""),
)


def default_rows(type_value=TYPE_MAGNETIC):
    """The inspection checks as printed on the form for this Type."""
    text = str(type_value or "").upper()
    if "PARALLEL" in text:
        return [
            {"no": index + 1, "desc": desc, "tolerance": tolerance,
             "inspection_1": "", "inspection_2": ""}
            for index, (desc, tolerance) in enumerate(PARALLEL_CHECKS)
        ]
    if "NON" in text:
        tolerance = DEFAULT_TOLERANCE_NON_MAGNETIC
        hardness = DEFAULT_HARDNESS_NON_MAGNETIC
    else:
        tolerance = DEFAULT_TOLERANCE
        hardness = DEFAULT_HARDNESS
    return [
        {"no": 1, "desc": "Material",
         "tolerance": "ALLOY STEEL", "inspection_1": "", "inspection_2": ""},
        {"no": 2, "desc": "Hardness",
         "tolerance": f"{hardness}\n{DEFAULT_HARDNESS_NOTE}",
         "inspection_1": "", "inspection_2": ""},
        {"no": 3, "desc": "Parallelism of Height",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 4, "desc": "Squareness of Side 1",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 5, "desc": "Squareness of Side 2",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 6, "desc": "Parallelism of Axis of 1 vee to face height",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 7, "desc": "Parallelism of Axis of 2 vee to face height",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 8, "desc": "Symmetricity of the Bisecting planes of small Vee "
                          "to the side face (off-set)",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
        {"no": 9, "desc": "Symmetricity of the Bisecting planes of big Vee "
                          "to the side face (off-set)",
         "tolerance": tolerance, "inspection_1": "", "inspection_2": ""},
    ]


# ============================================================
# STORAGE
# ============================================================

def _reports_file() -> Path:
    from app.services.paths import get_data_dir
    return get_data_dir() / REPORTS_FILE_NAME


def _norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().upper()


def report_key(cat_no, item_sr_no) -> str:
    return f"{_norm(cat_no)}|{_norm(item_sr_no)}"


def load_reports() -> list:
    path = _reports_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def find_report(cat_no, item_sr_no):
    key = report_key(cat_no, item_sr_no)
    for rec in load_reports():
        if report_key(rec.get("cat_no"), rec.get("item_sr_no")) == key:
            return rec
    return None


def upsert_report(record: dict) -> dict:
    """Insert or replace by (cat_no, item_sr_no). Returns the stored record."""
    records = load_reports()
    key = report_key(record.get("cat_no"), record.get("item_sr_no"))
    now = datetime.now().isoformat(timespec="seconds")
    record = dict(record)
    record["updated_at"] = now

    for idx, rec in enumerate(records):
        if report_key(rec.get("cat_no"), rec.get("item_sr_no")) == key:
            record["created_at"] = rec.get("created_at") or now
            records[idx] = record
            break
    else:
        record.setdefault("created_at", now)
        records.append(record)

    path = _reports_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return record


# ------------------------------------------------------------
# SERIAL REGISTRY
# ------------------------------------------------------------

_DATE_FORMATS = ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%d/%m/%y",
                 "%d.%m.%y", "%d %b %Y", "%d %B %Y")


def report_datetime(record):
    """Date the report was made: the typed Date, else the save timestamp."""
    text = str(record.get("date") or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    for key in ("created_at", "updated_at"):
        try:
            return datetime.fromisoformat(str(record.get(key) or ""))
        except ValueError:
            pass
    return None


def report_month(record):
    """(year, month) the report belongs to in the monthly register."""
    stamp = report_datetime(record)
    return (stamp.year, stamp.month) if stamp else None


def next_serial(cat_no) -> int:
    """Next Item Sr. No. for a model (numeric serials only)."""
    key = _norm(cat_no)
    highest = 0
    for rec in load_reports():
        if _norm(rec.get("cat_no")) != key:
            continue
        match = re.match(r"\s*(\d+)", str(rec.get("item_sr_no") or ""))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def delete_report(cat_no, item_sr_no) -> bool:
    records = load_reports()
    key = report_key(cat_no, item_sr_no)
    kept = [rec for rec in records
            if report_key(rec.get("cat_no"), rec.get("item_sr_no")) != key]
    if len(kept) == len(records):
        return False
    path = _reports_file()
    path.write_text(
        json.dumps(kept, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return True


# ============================================================
# PER-MODEL PARAMETERS
# ============================================================

def _profiles_file() -> Path:
    from app.services.paths import get_data_dir
    return get_data_dir() / PROFILES_FILE_NAME


def profile_key(kind, model) -> str:
    return f"{_norm(kind)}|{_norm(model)}"


def load_profiles() -> list:
    path = _profiles_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def find_profile(kind, model):
    key = profile_key(kind, model)
    for item in load_profiles():
        if profile_key(item.get("kind"), item.get("model")) == key:
            return item
    return None


def save_profile(kind, model, *, type_value="", unit="",
                 tolerances=None, readings=None) -> dict:
    """Remember the parameters typed for one model (per report kind)."""
    profiles = load_profiles()
    key = profile_key(kind, model)
    now = datetime.now().isoformat(timespec="seconds")
    record = {
        "kind": kind,
        "model": _norm(model),
        "type": type_value,
        "unit": unit,
        "tolerances": list(tolerances or []),
        "readings": [list(pair) for pair in (readings or [])],
        "updated_at": now,
    }

    for idx, item in enumerate(profiles):
        if profile_key(item.get("kind"), item.get("model")) == key:
            record["created_at"] = item.get("created_at") or now
            profiles[idx] = record
            break
    else:
        record.setdefault("created_at", now)
        profiles.append(record)

    path = _profiles_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(profiles, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return record


# ============================================================
# OUTPUT FOLDERS
# ============================================================

def _slug(value) -> str:
    text = re.sub(r"[^A-Za-z0-9.\-]+", "_", str(value or "").strip())
    return text.strip("_") or "NA"


def output_dirs():
    """(word_dir, pdf_dir) under the chosen output folder, for today."""
    from app.company import get_today_folder

    day = get_today_folder()
    word_dir = day / "inspection" / "word"
    pdf_dir = day / "inspection" / "pdf"
    word_dir.mkdir(parents=True, exist_ok=True)
    pdf_dir.mkdir(parents=True, exist_ok=True)
    return word_dir, pdf_dir


def excel_dir() -> Path:
    """Where the exported register workbooks go, for today."""
    from app.company import get_today_folder

    path = get_today_folder() / "inspection" / "excel"
    path.mkdir(parents=True, exist_ok=True)
    return path


def report_basename(cat_no, item_sr_no, prefix="Inspection_VBlock") -> str:
    return f"{prefix}_{_slug(cat_no)}_{_slug(item_sr_no)}"


# ============================================================
# CATALOG HELPERS
# ============================================================

_SIZE_RE = re.compile(
    r"SIZE\s*[:;–\-]*\s*("
    r"[0-9][0-9 .,]*[LlWwHh]?\s*[Xx×*]\s*"
    r"[0-9][0-9 .,]*[LlWwHh]?\s*[Xx×*]\s*"
    r"[0-9][0-9 .,]*[LlWwHh]?"
    r")",
    re.IGNORECASE,
)


def extract_size(name: str) -> str:
    """'SIZE: 50L X 70W X 95H mm' -> '50 X 70 X 95 MM'."""
    match = _SIZE_RE.search(name or "")
    if not match:
        return ""
    text = match.group(1)
    text = re.sub(r"\s*[Xx×*]\s*", " X ", text)
    text = re.sub(r"(?<=[0-9])\s*[LlWwHh](?=\s|$)", "", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if text.upper().endswith("MM"):
        text = text[:-2].strip()
    return f"{text.upper()} MM"


_ACCESSORY_WORDS = ("ONLY CLAMP", "CLAMP ONLY", "EMPTY BOX",
                    "ONLY SCREW", "SPARE")


_DIM_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s*[Xx×*]\s*"
    r"([0-9]+(?:\.[0-9]+)?)\s*[Xx×*]\s*"
    r"([0-9]+(?:\.[0-9]+)?)"
)


def parse_dimensions(size) -> dict:
    """'250 X 60 X 30 MM' -> length 250, width 60, thickness 30."""
    match = _DIM_RE.search(str(size or ""))
    if not match:
        return {"length": "", "width": "", "thickness": ""}
    return {
        "length": match.group(1),
        "width": match.group(2),
        "thickness": match.group(3),
    }


def record_dimensions(record) -> dict:
    """Register L/W/T for a record; parallel blocks fall back to the size."""
    if kind_for_type(record.get("type")) != KIND_PARALLEL:
        return {"length": "", "width": "", "thickness": ""}
    dims = {key: str(record.get(key) or "").strip()
            for key in ("length", "width", "thickness")}
    if not any(dims.values()):
        return parse_dimensions(record.get("size"))
    return dims


def _is_v_block(name: str) -> bool:
    upper = (name or "").upper()
    if any(word in upper for word in _ACCESSORY_WORDS):
        return False
    return bool(re.search(r"\bV[\s'\-]*BLOCKS?\b", name or "", re.IGNORECASE))


def _is_parallel_block(name: str) -> bool:
    upper = (name or "").upper()
    if any(word in upper for word in _ACCESSORY_WORDS):
        return False
    return "PARALLEL BLOCK" in upper


def _catalog_items(category: str, predicate) -> list:
    try:
        from app.services.catalog_service import get_products
        products = get_products()
    except Exception:
        return []

    out = []
    for product in products:
        if (product.get("category") or "").upper() != category:
            continue
        name = product.get("name") or product.get("description") or ""
        if not predicate(name):
            continue
        model = product.get("model") or ""
        if not model:
            continue
        out.append({
            "model": model,
            "name": name,
            "category": category,
            "size": (extract_size(name)
                     or extract_size(product.get("description") or "")),
        })
    return sorted(out, key=lambda item: item["model"])


def v_block_models(magnetic: bool = True) -> list:
    """V block models from the catalog, with parsed size."""
    if magnetic:
        return _catalog_items("MAGNETIC", _is_v_block)
    return _catalog_items("NON-MAGNETIC", _is_v_block)


def parallel_block_models() -> list:
    """'CRYSTAL' parallel block models from the catalog, with parsed size."""
    return _catalog_items("NON-MAGNETIC", _is_parallel_block)


def kind_for_type(type_value) -> str:
    """Report kind that scopes the saved parameters for a Type value."""
    text = str(type_value or "").upper()
    if "PARALLEL" in text:
        return KIND_PARALLEL
    if "NON" in text:
        return KIND_VBLOCK_NONMAGNETIC
    return KIND_VBLOCK_MAGNETIC


def models_for_type(type_value) -> list:
    kind = kind_for_type(type_value)
    if kind == KIND_PARALLEL:
        return parallel_block_models()
    return v_block_models(magnetic=(kind == KIND_VBLOCK_MAGNETIC))


def default_type_for(model: str) -> str:
    item = next((m for m in v_block_models(True) if m["model"] == model), None)
    return "Magnetic" if item else ""


def new_record(*, cat_no="", size="", item_sr_no="", qty="1", unit="PAIR",
               type_value=REPORT_TYPE_MAGNETIC, rows=None,
               ref_no="", date="", length="", width="", thickness="") -> dict:
    record = {
        "report_type": REPORT_TYPE,
        "type": type_value,
        "cat_no": cat_no,
        "size": size,
        "item_sr_no": item_sr_no,
        "qty": qty,
        "unit": unit,
        "ref_no": ref_no,
        "date": date,
        "length": length,
        "width": width,
        "thickness": thickness,
        "rows": rows if rows is not None else default_rows(type_value),
    }
    if (kind_for_type(type_value) == KIND_PARALLEL
            and not (length or width or thickness)):
        dims = parse_dimensions(size)
        record["length"] = dims["length"]
        record["width"] = dims["width"]
        record["thickness"] = dims["thickness"]
    return record


# ────────────────────────────────────────────────────────────────────────
# MAGNETIC-ONLY INSPECTION DEFAULTS
# Auto-loaded into every new MAGNETIC (V-Block) inspection report.
# Fields stay editable — the user can overwrite any value.
# Blank row (index 7) kept blank to match the paper form.
# NOT applied to Parallel Blocks or any other report type.
# ────────────────────────────────────────────────────────────────────────
MAGNETIC_DEFAULT_I = [
    "0.003", "0.002", "0.003", "0.002", "0.002",
    "0.003", "0.002", "", "0.003", "0.002",
]
MAGNETIC_DEFAULT_II = [
    "0.002", "0.003", "0.002", "0.003", "0.003",
    "0.002", "0.003", "", "0.002", "0.003",
]


def _apply_magnetic_defaults(rows):
    """Pre-fill inspection_1/2 ONLY for magnetic reports (editable at runtime)."""
    for idx, row in enumerate(rows):
        if idx < len(MAGNETIC_DEFAULT_I):
            row["inspection_1"] = MAGNETIC_DEFAULT_I[idx]
            row["inspection_2"] = MAGNETIC_DEFAULT_II[idx]
    return rows
