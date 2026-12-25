"""Point the app at a temporary database before any test imports it."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
FOLDER = tempfile.mkdtemp(prefix="resolveiq_tests_")
os.environ["RESOLVEIQ_DB"] = str(Path(FOLDER) / "app.db")
os.environ["RESOLVEIQ_SETTINGS"] = str(Path(FOLDER) / "no_secrets.toml")   # never a real Zendesk account
