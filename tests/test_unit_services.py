"""Unit tests for CRYSTAL's pure services (no UI, no network)."""

import unittest
from decimal import Decimal
from unittest.mock import patch

from app.services.amount_in_words import amount_in_words
from app.services import states_service
from app.services.quotation_number_service import (
    split_revision,
    next_revision_number,
)
from app.services import company_settings_service
from app.services.auth_service import UserSession, verify_credentials
import bcrypt


class AmountInWordsTests(unittest.TestCase):
    def test_indian_grouping(self):
        self.assertEqual(
            amount_in_words(1234567),
            "Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven Rupees Only",
        )
        self.assertEqual(
            amount_in_words(14717),
            "Fourteen Thousand Seven Hundred Seventeen Rupees Only",
        )

    def test_small_values(self):
        self.assertEqual(amount_in_words(0), "Zero Rupees Only")
        self.assertEqual(amount_in_words(5), "Five Rupees Only")
        self.assertEqual(amount_in_words(100), "One Hundred Rupees Only")
        self.assertEqual(amount_in_words(105), "One Hundred Five Rupees Only")

    def test_paise(self):
        self.assertEqual(
            amount_in_words(99999999.5),
            "Nine Crore Ninety Nine Lakh Ninety Nine Thousand Nine Hundred "
            "Ninety Nine Rupees and Fifty Paise Only",
        )


class StatesTests(unittest.TestCase):
    def test_abbreviations(self):
        self.assertEqual(states_service.resolve_state("mh"), "Maharashtra")
        self.assertEqual(states_service.resolve_state("MH"), "Maharashtra")
        self.assertEqual(states_service.resolve_state("ka"), "Karnataka")

    def test_city_mapping(self):
        self.assertEqual(states_service.get_state_by_city("pune"), "Maharashtra")
        self.assertEqual(states_service.get_state_by_city("Bangalore"), "Karnataka")

    def test_gstin_prefix(self):
        self.assertEqual(
            states_service.state_from_gstin("29ABCDE1234F1Z5"), "Karnataka")
        self.assertEqual(
            states_service.state_from_gstin("27AACFA6934B1ZT"), "Maharashtra")
        self.assertIsNone(states_service.state_from_gstin("bad"))

    def test_unknown_values(self):
        self.assertIsNone(states_service.resolve_state("Atlantis"))
        self.assertIsNone(states_service.get_state_by_city("Nowhere"))


class RevisionNumberTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(
            split_revision("CRY/26-27/077-R2"), ("CRY/26-27/077", 2))
        self.assertEqual(
            split_revision("CRY/26-27/077"), ("CRY/26-27/077", 0))

    def test_next(self):
        self.assertEqual(
            next_revision_number("CRY/26-27/077", []), "CRY/26-27/077-R1")
        self.assertEqual(
            next_revision_number("CRY/26-27/077-R1", []), "CRY/26-27/077-R2")
        self.assertEqual(
            next_revision_number(
                "CRY/26-27/077", ["CRY/26-27/077-R2"]),
            "CRY/26-27/077-R3",
        )
        self.assertEqual(
            next_revision_number(
                "CRY/26-27/077", ["CRY/26-27/077-R1", "CRY/26-27/077-R2"]),
            "CRY/26-27/077-R3",
        )


class CompanySettingsTests(unittest.TestCase):
    def test_defaults(self):
        settings = company_settings_service.load_settings()
        for key in ("name", "state", "state_code", "prefix"):
            self.assertTrue(settings.get(key), key)
        self.assertEqual(settings["state"], "Maharashtra")
        self.assertEqual(settings["state_code"], "27")


class AuthTests(unittest.TestCase):
    @staticmethod
    def _user(password, active=True):
        return {
            "user_id": "u1",
            "username": "admin",
            "full_name": "Admin",
            "is_active": active,
            "password": bcrypt.hashpw(
                password.encode(), bcrypt.gensalt(rounds=4)
            ).decode(),
        }

    def test_success(self):
        user = self._user("secret")
        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: user), \
             patch("app.services.auth_service.get_user_modules",
                   lambda uid: ["Crystal"]), \
             patch("app.services.auth_service._log_login_to_sheet",
                   lambda s: None):
            session = verify_credentials("admin", "secret")
        self.assertIsInstance(session, UserSession)
        self.assertEqual(session.modules, ["Crystal"])

    def test_wrong_password(self):
        user = self._user("secret")
        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: user):
            self.assertIsNone(verify_credentials("admin", "nope"))

    def test_inactive(self):
        user = self._user("secret", active=False)
        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: user):
            self.assertIsNone(verify_credentials("admin", "secret"))

    def test_no_modules(self):
        user = self._user("secret")
        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: user), \
             patch("app.services.auth_service.get_user_modules",
                   lambda uid: []):
            self.assertIsNone(verify_credentials("admin", "secret"))

    def test_known_user_never_touches_network(self):
        user = self._user("secret")
        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: user), \
             patch("app.services.auth_service.get_user_modules",
                   lambda uid: ["Crystal"]), \
             patch("app.services.auth_service._log_login_to_sheet",
                   lambda s: None), \
             patch("app.services.user_service.refresh_users") as refresh:
            verify_credentials("admin", "secret")
        refresh.assert_not_called()

    def test_unknown_user_checks_sheet_briefly(self):
        calls = []

        def _refresh(timeout=5):
            calls.append(timeout)

        with patch("app.services.auth_service.find_user_by_username",
                   lambda name: None), \
             patch("app.services.user_service.refresh_users", _refresh):
            self.assertIsNone(verify_credentials("typo", "x", refresh_timeout=0.1))
        self.assertEqual(calls, [0.1])


class DocumentPriceTests(unittest.TestCase):
    def test_gst_split(self):
        taxable = Decimal("43944.00")
        igst = (taxable * Decimal("18") / Decimal("100")).quantize(
            Decimal("0.01"))
        self.assertEqual(str(igst), "7909.92")
        cgst = (taxable * Decimal("9") / Decimal("100")).quantize(
            Decimal("0.01"))
        self.assertEqual(str(igst), str(cgst * 2))

    def test_round_off_reconciles(self):
        base = Decimal("4898.75") + Decimal("881.78")
        grand = int(base.to_integral_value())
        self.assertEqual(float(Decimal(grand) - base), 0.47)
        self.assertEqual(grand, 5781)


if __name__ == "__main__":
    unittest.main(verbosity=2)
