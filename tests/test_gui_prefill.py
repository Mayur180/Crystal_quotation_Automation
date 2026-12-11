"""GUI smoke tests with hidden Tk windows (no visible windows, no writes)."""

import unittest
from unittest.mock import patch

RECORD = {
    "quotation_number": "CRY/26-27/077-R2",
    "customer_name": "S poojakiran",
    "customer_company": "SRI RAMA INDUSTRIAL PRODUCTS & SUPPLIES",
    "customer_email": "sriramaips2017@gmail.com",
    "customer_address": "No 6/205, narayanswamy layout, anekal",
    "customer_city": "Bangalore",
    "customer_state": "Karnataka",
    "customer_pincode": "562106",
    "model": "AA-1801 H.",
    "items": [
        {"model": "AA-1801 H.", "hsn": "85059000", "price": 14410, "qty": 1,
         "discount": 2882, "raw_discount": 20, "disc_mode": "Percentage (%)",
         "total": 11528},
        {"model": "AA-1806 H", "hsn": "85059000", "price": 40520, "qty": 1,
         "discount": 8104, "raw_discount": 20, "disc_mode": "Percentage (%)",
         "total": 32416},
    ],
    "totals": {"subtotal": 43944, "packing": "1318.32", "transportation": "0",
               "buyback": "0", "gst_type": "IGST", "gst_rate": "18",
               "grand_total": 53380},
}


class FormPrefillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import tkinter as tk
            cls.tk = tk
            cls.root = tk.Tk()
            cls.root.withdraw()
        except Exception as exc:  # no display
            raise unittest.SkipTest(f"Tk unavailable: {exc}")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def _form(self, record):
        from ui.crystal.quotation_form import QuotationForm
        with patch.object(QuotationForm, "_refresh_terms_from_cloud",
                          lambda self: None):
            form = QuotationForm(
                app=self.root, parent=self.root, prefill=record,
                revision_number="CRY/26-27/077-R3",
            )
        form.withdraw()
        self.root.update()
        return form

    def test_revise_prefill_opens_product_step_with_data(self):
        form = self._form(RECORD)
        try:
            self.assertEqual(form.current_step, 2)
            self.assertEqual(form.customer_name.get(), "S poojakiran")
            self.assertEqual(form.email.get(), "sriramaips2017@gmail.com")
            self.assertEqual(form.city.get(), "Bangalore")
            self.assertEqual(form.state.get(), "Karnataka")
            self.assertEqual(len(form.items), 2)
            self.assertEqual(form.gst_type.get(), "IGST")
        finally:
            form.destroy()

    def test_gst_follows_customer_state(self):
        form = self._form({})
        try:
            form.state.set("Karnataka")
            form._sync_gst_type_with_state()
            self.assertEqual(form.gst_type.get(), "IGST")
            form.state.set("Maharashtra")
            form._sync_gst_type_with_state()
            self.assertEqual(form.gst_type.get(), "CGST + SGST")
        finally:
            form.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
