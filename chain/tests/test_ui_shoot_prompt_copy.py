from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_manual_ui_shoot_staging_copies_its_local_modules():
    prompt = (ROOT / "chain/prompts/ui-review.md").read_text(encoding="utf-8")
    staging = prompt.split("c. Your own staging on the given stack:", 1)[1].split("   d. Terminal", 1)[0]

    assert "{{WT}}/chain/screenshot_quality.py" in staging
    assert "{{WT}}/chain/system_load.py" in staging, "the copied shooter cannot import its load helper"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
