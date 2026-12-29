"""Fixture configurations keep their work folder inside their private temporary directory."""
import json
import unittest
from pathlib import Path

import fixture_config  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]


class FixtureConfigPrivateWork(unittest.TestCase):
    def test_default_work_is_private_and_test_settings_is_not_home_based(self):
        defaults = json.loads((ROOT / "chain/tests/test-settings.json").read_text(encoding="utf-8"))
        self.assertFalse(defaults["paths"]["work"].startswith("~/"))

        manifest = Path(fixture_config.make())
        settings = json.loads((manifest.parent / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(settings["paths"]["work"]), manifest.parent.parent / "work")


if __name__ == "__main__":
    raise SystemExit(unittest.main())
