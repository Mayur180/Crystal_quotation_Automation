"""Run the CRYSTAL test suite.

Usage:
    python -m tests.run_all            # unit + integration + smoke + GUI
    python -m tests.run_all --pdf      # also the Word/PDF end-to-end test

Exit code 0 only when everything passes.
"""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv):
    if "--pdf" in argv:
        os.environ["CRYSTAL_E2E_PDF"] = "1"

    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py",
                            top_level_dir=str(ROOT))
    result = unittest.TextTestRunner(verbosity=2).run(suite)

    print("\n" + "=" * 60)
    print(f"Ran {result.testsRun} tests | "
          f"failures {len(result.failures)} | "
          f"errors {len(result.errors)} | "
          f"skipped {len(result.skipped)}")
    print("=" * 60)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
