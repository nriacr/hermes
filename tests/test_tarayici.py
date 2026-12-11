"""Hermes Tarayıcı eklentisi paketi (ayrı yerel eklenti; Hermes uygulamasından bağımsız)."""
import py_compile
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "tarayici"


class TarayiciTests(unittest.TestCase):
    def test_slug_is_kept_and_version_is_semver(self):
        config = (DIR / "config.yaml").read_text()
        self.assertIn("slug: hermes_browser", config)  # same slug keeps the profile and data
        self.assertRegex(config, r'(?m)^version: "\d+\.\d+\.\d+"$')

    def test_scripts_compile_and_shell_files_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("cart_bridge.py", "purchase_worker.py"):
                py_compile.compile(str(DIR / name), cfile=str(Path(tmp) / name), doraise=True)
        for name in ("run.sh", "browser.sh"):
            subprocess.run(["sh", "-n", str(DIR / name)], check=True)

    def test_no_secrets_or_profile_data_are_committed(self):
        for path in DIR.iterdir():
            if path.is_file():
                text = path.read_text(errors="ignore")
                self.assertIsNone(re.search(r"(?i)(?:bearer\s+[A-Za-z0-9_\-]{20,}|sk-[A-Za-z0-9]{20,}|ghp_\w{20,})", text), path.name)
        self.assertFalse(list(DIR.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main()
