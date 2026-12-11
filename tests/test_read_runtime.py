"""runtime_base: one clean base URL, no double slash, empty host rejected."""

import unittest

from tools.read_runtime import runtime_base


class RuntimeBaseTests(unittest.TestCase):
    def test_trailing_slash_is_removed_from_the_chosen_url(self):
        self.assertEqual(runtime_base({"HA_URL": "http://ha.example:8123/"}), "http://ha.example:8123")
        self.assertEqual(runtime_base({"HA_URL": "http://ha.example:8123//"}), "http://ha.example:8123")

    def test_host_builds_the_url_and_default_is_generic(self):
        self.assertEqual(runtime_base({"HA_HOST": "pi.example"}), "http://pi.example:8123")
        self.assertEqual(runtime_base({}), "http://homeassistant.local:8123")

    def test_empty_host_is_rejected_early(self):
        with self.assertRaises(ValueError):
            runtime_base({"HA_HOST": " "})
        self.assertEqual(runtime_base({"HA_URL": "http://x:1", "HA_HOST": ""}), "http://x:1")

    def test_bad_address_stops_before_any_home_assistant_call(self):
        from unittest.mock import patch
        from pathlib import Path
        from tools import read_runtime
        with patch.dict("os.environ", {"HA_HOST": " ", "HA_URL": ""}), \
             patch.object(read_runtime, "rpc", side_effect=AssertionError("rpc called")):
            with self.assertRaises(ValueError):
                read_runtime.read_runtime(Path("/nonexistent"))


if __name__ == "__main__":
    unittest.main()
