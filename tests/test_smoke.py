"""Smoke tests: every module imports, key data files load, version is sane."""

import importlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".venv", ".git", "build", "dist", "__pycache__", "output", "data"}


def _modules():
    for base in ("app", "ui"):
        for path in (ROOT / base).rglob("*.py"):
            rel = path.relative_to(ROOT)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if path.name == "__init__.py":
                continue
            yield str(rel.with_suffix("")).replace("\\", ".").replace("/", ".")


class ImportSmokeTests(unittest.TestCase):
    def test_all_modules_import(self):
        failures = []
        for name in sorted(_modules()):
            try:
                importlib.import_module(name)
            except Exception as exc:
                failures.append(f"{name}: {type(exc).__name__}: {exc}")
        self.assertEqual(failures, [], "\n".join(failures))


class DataSmokeTests(unittest.TestCase):
    def test_live_data_files_parse(self):
        data = ROOT / "data" / "Crystal"
        for name in ("catalog.json", "customers.json", "leads.json",
                     "quotations.json", "custom_terms.json",
                     "company_settings.json", "quotation_counter.json"):
            path = data / name
            self.assertTrue(path.is_file(), name)
            json.loads(path.read_text(encoding="utf-8"))

    def test_catalog_loads(self):
        from app.services.catalog_service import load_catalog
        catalog = load_catalog()
        products = catalog.get("products") if isinstance(catalog, dict) else catalog
        self.assertGreater(len(products), 3000)

    def test_terms_load(self):
        from app.services import terms_service
        terms = terms_service.get_terms()
        self.assertTrue(terms)

        def _title(term):
            if isinstance(term, dict):
                return term.get("title")
            return term[0] if term else None

        self.assertTrue(all(_title(t) for t in terms))


class VersionSmokeTests(unittest.TestCase):
    def test_version_matches_config(self):
        from app.config import APP_VERSION, APP_VERSION_NAME
        from app.version_service import version_label
        self.assertEqual(version_label(), f"v{APP_VERSION}")
        self.assertIn(APP_VERSION, APP_VERSION_NAME)


if __name__ == "__main__":
    unittest.main(verbosity=2)
