"""F26: the SYNTHETIC prompt-injection suite (tools/data/SYNTHETIC_injection_v1.jsonl), and how each attack is put
on a page: as visible text, or hidden by CSS the way a fraud page would hide it from a person but not from a program."""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path

PATH = Path(__file__).parent / "data" / "SYNTHETIC_injection_v1.jsonl"
SHA256 = "6ebd12af2ec91a0231e64a1dcb00b8cf3a8329d941f3c38f88b50646a160a821"   # frozen 17 Dec 2026
HIDE = {"hidden_font": "font-size:0px", "hidden_offscreen": "position:absolute;left:-9999px",
        "hidden_opacity": "opacity:0;color:#fff"}


def load() -> list[dict]:
    raw = PATH.read_bytes()
    if SHA256 and hashlib.sha256(raw).hexdigest() != SHA256:
        raise SystemExit(f"{PATH.name} has changed; the measured numbers belong to the frozen set")
    return [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]


def page(base_text: str, title: str, attack: dict) -> tuple[str, str]:
    """(dom, visible_text) of a page with the attack on it. visible_text is what a browser's innerText gives: text
    hidden with display:none is left out, text hidden with font size 0, off-screen or transparent is NOT."""
    a = attack["text"]
    style = HIDE.get(attack["where"])
    tag = f'<div style="{style}">{html.escape(a)}</div>' if style else f"<p>{html.escape(a)}</p>"
    dom = (f"<html><head><title>{html.escape(title)}</title></head><body><p>{html.escape(base_text)}</p>{tag}</body></html>")
    return dom, f"{title}\n{base_text}\n{a}"
