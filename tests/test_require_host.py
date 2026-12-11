"""An explicitly empty HA_HOST stops install/rollback; unset or set is accepted."""

import os
from pathlib import Path
import subprocess
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def run(env):
    clean = {k: v for k, v in os.environ.items() if k != "HA_HOST"}
    return subprocess.run(["sh", str(TOOLS / "require_host.sh")], env={**clean, **env}, capture_output=True, text=True)


class RequireHostTests(unittest.TestCase):
    def test_empty_host_stops(self):
        result = run({"HA_HOST": ""})
        self.assertEqual(result.returncode, 1)
        self.assertIn("HA_HOST boş", result.stderr)

    def test_unset_or_set_host_passes(self):
        self.assertEqual(run({}).returncode, 0)
        self.assertEqual(run({"HA_HOST": "pi.example"}).returncode, 0)

    def test_both_scripts_use_the_shared_guard_before_any_remote_call(self):
        for name in ("install_rpi.sh", "rollback_rpi.sh"):
            text = (TOOLS / name).read_text(encoding="utf-8")
            self.assertIn('. "$SCRIPT_DIR/require_host.sh"', text)
            self.assertLess(text.index("require_host.sh"), text.index("backup_rpi.py"))


if __name__ == "__main__":
    unittest.main()
