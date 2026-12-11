"""Shared helpers for the CRYSTAL test suite.

Every test that touches storage redirects the data directories to a
throw-away temp folder, so the live data in <repo>/data is never written.
"""

import contextlib
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch


@contextlib.contextmanager
def temp_data_dirs():
    """Point every data-dir resolver at a fresh temp folder."""
    root = Path(tempfile.mkdtemp(prefix="crystal_test_"))
    crystal = root / "Crystal"
    crystal.mkdir(parents=True)

    import app.services.paths as paths

    with patch.object(paths, "get_data_root", lambda: root), \
         patch.object(paths, "get_data_dir", lambda: crystal):
        # Modules that cached the path at import time need the override too.
        from app.services import quotation_history_service as hist
        from app.services import quotation_number_service as nums
        from app.services import cloud_sync

        with patch.object(hist, "DATA_DIR", crystal), \
             patch.object(hist, "HISTORY_FILE", crystal / "quotations.json"), \
             patch.object(hist, "_CLOUD_CACHE", None), \
             patch.object(nums, "DATA_DIR", crystal), \
             patch.object(nums, "COUNTER_FILE", crystal / "quotation_counter.json"), \
             patch.dict(cloud_sync._QUOTES_CACHE, {"module": None, "data": [], "timestamp": 0.0}), \
             patch.dict(cloud_sync._CUSTOMERS_CACHE, {"module": None, "data": [], "timestamp": 0.0}):
            try:
                yield crystal
            finally:
                shutil.rmtree(root, ignore_errors=True)


@contextlib.contextmanager
def no_sheet_writes():
    """Stop quotation saves from touching the network or the customer store."""
    with patch("app.services.google_sheet_service.send_to_sheet", lambda *a, **k: None), \
         patch("app.services.customer_service.save_customer", lambda *a, **k: None):
        yield


def fake_sheet_rows():
    return [
        {
            "Date": "28-11-2026", "User": "COMP-1",
            "Quotation No": "CRY/26-27/077", "Customer": "S poojakiran",
            "Company": "SRI RAMA INDUSTRIAL PRODUCTS & SUPPLIES",
            "Phone": "8624012775", "Email": "sriramaips2017@gmail.com",
            "Address": "No 6/205, narayanswamy layout, anekal",
            "City": "Bangalore", "State": "Karnataka", "Pincode": "562106",
            "GSTIN": "", "Model": "AA-1801 H.",
            "Grand Total": 68335,
            "Status": "Draft",
            "Items": '[{"model":"AA-1801 H.","hsn":"85059000","qty":1,"price":14410,'
                     '"discount":2882,"total":11528,"disc_mode":"Percentage (%)"},'
                     '{"model":"AA-1806 H","hsn":"85059000","qty":1,"price":40520,'
                     '"discount":8104,"total":32416,"disc_mode":"Percentage (%)"}]',
            "Totals": '{"subtotal":43944,"packing":1318.32,"gst_type":"IGST",'
                      '"gst_rate":"18","grand_total":53380}',
            "Type": "Quotation",
        },
        {
            "Date": "27-11-2026", "User": "COMP-1",
            "Quotation No": "CRY/26-27/078", "Customer": "old",
            "Company": "Old Co", "Grand Total": 100, "Status": "Draft",
        },
        {
            "Date": "26-11-2026", "User": "COMP-1",
            "Quotation No": "AA/VMM/26-27/001", "Customer": "vmm",
            "Company": "VMM Co", "Grand Total": 1, "Status": "Draft",
        },
    ]
