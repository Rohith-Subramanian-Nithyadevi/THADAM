"""Copies the wording the complaint report (F30) shares with the screens out of the UI catalogs into app/data/report_labels.json.

The app's image has no UI source, so the report needs its own copy. tests/test_report_model.py fails when the two differ.
Run after changing one of the groups below:   python tools/report_labels.py
"""

import json
from pathlib import Path

GROUPS = ("risk", "status_label", "outcome", "indicator", "role_of", "family", "steps", "ps_field", "blacklist", "ci.facts", "ci.sus",
          "ci.ids.g", "case.state", "case.action", "case.kind", "case.visit", "payment.value", "payment.p", "payment.by",
          "profile.state", "ai.why", "ai.signal", "ai.from", "monitoring.tier", "monitoring.level", "campaigns.status",
          "campaigns.source", "site.links", "footer.human")


def leaves(node, prefix=""):
    for key, value in node.items():
        if isinstance(value, dict):
            yield from leaves(value, f"{prefix}{key}.")
        else:
            yield prefix + key, value


def build(locales: Path) -> dict:
    en, ta = (dict(leaves(json.loads((locales / f"{x}.json").read_text(encoding="utf-8")))) for x in ("en", "ta"))
    return {k: [v, ta[k]] for k, v in en.items() if any(k == g or k.startswith(g + ".") for g in GROUPS)}


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1]
    out = here / "app" / "data" / "report_labels.json"
    got = build(here.parent / "frontend" / "src" / "locales")
    out.write_text(json.dumps(got, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(len(got), "labels")
