"""Integration tests: cloud sync parsing, tombstones, history storage."""

import json
import unittest
from unittest.mock import patch

from tests.support import (
    temp_data_dirs, no_sheet_writes, fake_sheet_rows,
)
from app.services import cloud_sync
from app.services import quotation_history_service as hist


class _FakeResponse:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload

    def json(self):
        return self._payload


def _sheet_get(url, timeout=None, **kwargs):
    return _FakeResponse({"status": "ok", "rows": fake_sheet_rows()})


class CloudFetchTests(unittest.TestCase):
    def test_rows_map_customer_fields(self):
        with temp_data_dirs(), \
             patch("app.services.cloud_sync.requests.get", _sheet_get):
            rows = cloud_sync.fetch_quotations_from_cloud(
                force=True, module="CRYSTAL", silent=True)
        rec = next(r for r in rows if r["quotation_number"] == "CRY/26-27/077")
        self.assertEqual(rec["customer_email"], "sriramaips2017@gmail.com")
        self.assertEqual(rec["customer_city"], "Bangalore")
        self.assertEqual(rec["customer_state"], "Karnataka")
        self.assertEqual(rec["customer_pincode"], "562106")
        self.assertEqual(rec["customer_phone"], "8624012775")
        self.assertEqual(len(rec["items"]), 2)
        self.assertEqual(rec["totals"]["gst_type"], "IGST")

    def test_module_filter_and_type(self):
        with temp_data_dirs(), \
             patch("app.services.cloud_sync.requests.get", _sheet_get):
            rows = cloud_sync.fetch_quotations_from_cloud(
                force=True, module="CRYSTAL", silent=True)
        numbers = {r["quotation_number"] for r in rows}
        self.assertIn("CRY/26-27/077", numbers)
        self.assertNotIn("AA/VMM/26-27/001", numbers)

    def test_tombstoned_rows_are_hidden(self):
        with temp_data_dirs() as crystal:
            (crystal / "deleted_quotations.json").write_text(
                json.dumps(["CRY/26-27/078"]), encoding="utf-8")
            with patch("app.services.cloud_sync.requests.get", _sheet_get):
                rows = cloud_sync.fetch_quotations_from_cloud(
                    force=True, module="CRYSTAL", silent=True)
        numbers = {r["quotation_number"] for r in rows}
        self.assertNotIn("CRY/26-27/078", numbers)
        self.assertIn("CRY/26-27/077", numbers)

    def test_unmark_removes_only_that_number(self):
        with temp_data_dirs() as crystal:
            path = crystal / "deleted_quotations.json"
            path.write_text(
                json.dumps(["CRY/26-27/077", "CRY/26-27/078"]),
                encoding="utf-8")
            cloud_sync.unmark_quotation_deleted("CRY/26-27/077")
            left = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(left, ["CRY/26-27/078"])

    def test_bad_json_items_are_ignored(self):
        rows = [
            {"Quotation No": "CRY/26-27/081", "Customer": "x",
             "Items": "not-json", "Totals": "not-json"},
        ]
        with temp_data_dirs(), \
             patch("app.services.cloud_sync.requests.get",
                   lambda url, timeout=None, **k:
                   _FakeResponse({"status": "ok", "rows": rows})):
            got = cloud_sync.fetch_quotations_from_cloud(
                force=True, module="CRYSTAL", silent=True)
        self.assertEqual(got[0]["items"], [])
        self.assertEqual(got[0]["totals"], {})


class HistoryStorageTests(unittest.TestCase):
    def _result(self, number="CRY/26-27/900"):
        return {
            "quotation_number": number,
            "quotation_date": "28-11-2026",
            "customer_name": "Test Customer",
            "customer_company": "TEST CO",
            "customer_city": "Pune",
            "customer_state": "Maharashtra",
            "model": "AA-1801 H.",
            "doc_type": "quotation",
            "items": [{"model": "AA-1801 H.", "price": 100, "qty": 1,
                       "discount": 0, "total": 100}],
            "totals": {"subtotal": 100, "grand_total": 118,
                       "gst_type": "CGST + SGST"},
            "machine_price": 100,
            "machine_qty": 1,
        }

    def test_save_load_roundtrip(self):
        with temp_data_dirs(), no_sheet_writes():
            rec = hist.save_quotation(self._result())
            self.assertEqual(rec["quotation_number"], "CRY/26-27/900")
            got = hist.get_quotation("CRY/26-27/900")
            self.assertEqual(got["customer_state"], "Maharashtra")
            self.assertEqual(len(got["items"]), 1)
            self.assertEqual(got["grand_total"], "118.00")

    def test_save_is_idempotent(self):
        with temp_data_dirs(), no_sheet_writes():
            hist.save_quotation(self._result())
            hist.save_quotation(self._result())
            self.assertEqual(len(hist.load_local_quotations()), 1)

    def test_save_unmarks_tombstone(self):
        with temp_data_dirs() as crystal, no_sheet_writes():
            (crystal / "deleted_quotations.json").write_text(
                json.dumps(["CRY/26-27/900"]), encoding="utf-8")
            hist.save_quotation(self._result())
            left = json.loads(
                (crystal / "deleted_quotations.json").read_text(encoding="utf-8"))
            self.assertEqual(left, [])

    def test_merged_fetch_fills_blank_fields(self):
        local = {"quotation_number": "CRY/26-27/901",
                 "customer_email": "", "items": [{"model": "X"}]}
        cloud = {"quotation_number": "CRY/26-27/901",
                 "customer_email": "a@b.com", "customer_state": "Karnataka"}
        with temp_data_dirs():
            hist._save_raw([local])
            with patch(
                "app.services.cloud_sync.fetch_quotations_from_cloud",
                lambda **kw: [cloud],
            ):
                merged = hist.fetch_quotations_merged(module="Crystal",
                                                      silent=True)
        rec = merged[0]
        self.assertEqual(rec["customer_email"], "a@b.com")
        self.assertEqual(rec["customer_state"], "Karnataka")
        self.assertEqual(rec["items"], [{"model": "X"}])


if __name__ == "__main__":
    unittest.main(verbosity=2)
