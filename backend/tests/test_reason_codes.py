"""Every reason the health check can give has an English and a Tamil sentence in the UI.

The officer screen shows these sentences instead of technical detail (wireframe 00 rev 2).
"""

import json
import os
from pathlib import Path

import pytest

from app.health import REASON_CODES

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
LOCALES = REPO / "frontend" / "src" / "locales"
PLURAL = {"worker_ok", "aiq_waiting"}  # sentences with a count use i18next plural keys (_one / _other)


@pytest.mark.parametrize("lang", ["en", "ta"])
def test_every_reason_code_has_a_sentence(lang):
    reasons = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))["health"]["reason"]
    for code in REASON_CODES:
        keys = [f"{code}_one", f"{code}_other"] if code in PLURAL else [code]
        for key in keys:
            assert reasons.get(key, "").strip(), f"{lang}: no sentence for {key}"


def test_no_sentence_for_a_code_that_does_not_exist():
    reasons = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))["health"]["reason"]
    known = set(REASON_CODES) | {"unknown_code"}
    for key in reasons:
        base = key.removesuffix("_one").removesuffix("_other")
        assert base in known, f"sentence {key} has no matching reason code"
