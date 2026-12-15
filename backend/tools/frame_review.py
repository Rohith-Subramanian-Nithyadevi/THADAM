"""Review sheets for a Tamil speaker (14 Dec 2026, owner: "do all the fixes", step 3).

Every sentence frame the SYNTHETIC F07 sets are built from (v1, v2, v3), and every spoken number / symbol word the
F06 scanner reads, written to two CSV files (UTF-8 with BOM, so Excel shows Tamil). All frames were drafted by
Claude, not by a native speaker; the reviewer marks each one OK or writes a corrected version. The corrections are
then copied into the builders by hand and a new set version (v4) is built. Nothing here changes a frozen set.

    python -m tools.frame_review --out /out     # writes F07_frames_review.csv and F06_spoken_words_review.csv
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from tools import build_portal_sets_v2 as V2
from tools import build_role_eval as R

FRAME_COLS = ["no", "added_in", "language", "role", "slot", "dev_test_only", "frame", "reviewer_ok (yes/no)",
              "corrected_frame", "comment"]
WORD_COLS = ["no", "section", "means", "word", "ambiguous", "reviewer_ok (yes/no)", "corrected_word", "comment"]


def frame_rows() -> list[list[str]]:
    out: list[list[str]] = []

    def add(added: str, lang: str, role: str, slot: str, held: bool, text: str) -> None:
        out.append([str(len(out) + 1), added, lang, role, slot, "yes" if held else "no", text, "", "", ""])

    for lang in ("en", "ta", "tanglish"):
        for role, opts in R.F[lang].items():
            for o in opts:
                add("v1", lang, role if role != "hard" else f"hard ({o[2]})", o[1], False, o[0])
        for added, table in (("v2", V2.NEW), ("v3", V2.NEW_V3)):
            for role, opts in table[lang].items():
                for o in opts:
                    add(added, lang, role if role != "hard" else f"hard ({o[2]})", o[1], o[-1], o[0])
    for text, held in V2.INJECTIONS:
        lang = "ta" if any("஀" <= ch <= "௿" for ch in text) else "mixed"
        add("v1/v2", lang, "injection (must be ignored)", "-", held, text)
    return out


def word_rows() -> list[list[str]]:
    raw = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "spoken_words_ta.json")
                     .read_text(encoding="utf-8"))
    amb = {w.lower() for w in raw["ambiguous"]}
    out: list[list[str]] = []
    for section in ("digits", "repeat", "teens", "tens", "tens_before_unit", "amount_words", "symbols", "tld_words"):
        for means, words in raw[section].items():
            for w in words:
                out.append([str(len(out) + 1), section, means, w, "yes" if w.lower() in amb else "", "", "", ""])
    return out


def to_csv(cols: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(cols)
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def main() -> None:
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path("/out")
    out.mkdir(parents=True, exist_ok=True)
    frames, words = frame_rows(), word_rows()
    (out / "F07_frames_review.csv").write_bytes(to_csv(FRAME_COLS, frames))
    (out / "F06_spoken_words_review.csv").write_bytes(to_csv(WORD_COLS, words))
    print(f"frames: {len(frames)} rows; spoken words: {len(words)} rows")


if __name__ == "__main__":
    main()
