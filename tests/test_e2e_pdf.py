"""End-to-end: generate real quotation PDFs through Word and verify them.

Slow (needs Microsoft Word); opt in with CRYSTAL_E2E_PDF=1.
"""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

RUN = os.environ.get("CRYSTAL_E2E_PDF") == "1"

TERMS = [
    {"title": "Delivery", "value": "WITHIN 2-3 WEEKS"},
    {"title": "Payment", "value": "100 % AGAINST PROFORMA INVOICE"},
    {"title": "Packing Charges", "value": "@3.5%"},
    {"title": "Transport Charges", "value": "FREIGHT TO PAY BASIS"},
    {"title": "Validity", "value": "15 DAYS"},
    {"title": "Warranty", "value": "1 Year warranty from the date of purchase. "
                                 "Warranty applicable on manufacturing defects only."},
]

ITEMS = [
    ("AA-1801 H.", 14410, 2882, 11528),
    ("AA-1806 H", 40520, 8104, 32416),
    ("AA-1933 - H", 12590, 2518, 10072),
    ("AA-1926", 210, 252, 1008),
    ("AA-1927", 250, 300, 1200),
]


@unittest.skipUnless(RUN, "set CRYSTAL_E2E_PDF=1 to run the Word/PDF test")
class PdfEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import quotation_generator_crystal as qgc
        cls.qgc = qgc
        cls.tmp = Path(tempfile.mkdtemp(prefix="crystal_pdf_e2e_"))
        (cls.tmp / "word").mkdir()
        (cls.tmp / "pdf").mkdir()
        cls._orig = (qgc.get_word_dir, qgc.get_pdf_dir, qgc._save_quotation_history)
        qgc.get_word_dir = lambda: cls.tmp / "word"
        qgc.get_pdf_dir = lambda: cls.tmp / "pdf"
        qgc._save_quotation_history = None

    @classmethod
    def tearDownClass(cls):
        cls.qgc.get_word_dir, cls.qgc.get_pdf_dir, cls.qgc._save_quotation_history = cls._orig
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _generate(self, number, items):
        return self.qgc.generate_quotation(
            customer_name="S poojakiran",
            customer_company="SRI RAMA INDUSTRIAL PRODUCTS & SUPPLIES",
            customer_address="No 6/205, narayanswamy layout, anekal",
            city="Bangalore", state="Karnataka", pincode="562106",
            phone="8624012775", gstin="", contact_person="S poojakiran",
            model=items[0]["model"], machine_price=items[0]["price"],
            machine_qty=1, items=items, transportation=0,
            gst_type="IGST", gst_rate=18, selected_terms=TERMS,
            quotation_number=number, doc_type="quotation", generate_pdf=True,
        )

    def setUp(self):
        self.items = [
            {"model": m, "hsn": "85059000", "qty": 1, "price": p,
             "discount": d, "disc_mode": "Amount (₹)", "total": t}
            for m, p, d, t in ITEMS
        ]

    def _check_pdf(self, result, check_state_line=True):
        import pymupdf as fitz
        pdf = Path(result["pdf_path"])
        self.assertTrue(pdf.exists())
        doc = fitz.open(pdf)
        try:
            self.assertEqual(doc.page_count, 1, "quotation must stay one page")
            text = " ".join(doc[0].get_text().split())
            self.assertIn("TERMS AND CONDITIONS", text)
            self.assertIn("Bank Details", text)
            self.assertIn("Amount In Words", text)
            self.assertIn("Grand Total", text)
            if check_state_line:
                self.assertIn("State Code : 29 Karnataka (IGST)", text)
            # Stretched description row must still fit above the footer.
            footer_top = min(
                b[1] for b in doc[0].get_text("blocks")
                if "ARMATECH ASSOCIATES |" in b[4]
            )
            content_bottom = max(
                b[3] for b in doc[0].get_text("blocks")
                if b[4].strip() and b[1] < footer_top - 20
            )
            self.assertLess(content_bottom, footer_top + 20)
        finally:
            doc.close()

    def test_five_item_quotation(self):
        result = self._generate("CRY/26-27/996", self.items)
        self._check_pdf(result)

    def test_one_item_quotation(self):
        result = self._generate("CRY/26-27/997", self.items[:1])
        self._check_pdf(result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
