"""WARC 1.1 and WACZ 1.1.1 writer for one capture (F13). Standard library only.

What goes in: the rendered page (the DOM after scripts ran), its visible text and the screenshot, as WARC `resource`
records. THADAM's capture does not keep every network response, so this is the page as seen, not a full copy of the
site: images, style sheets and scripts loaded by the page are not inside. The WARC info record says so.

Output is byte-identical for the same input (fixed times, fixed record IDs), so a bundle can be rebuilt and compared.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

NOTE = ("Rendered page, visible text and screenshot only. Images, style sheets and scripts loaded by the page were "
        "not kept.")
NS = uuid.UUID("7b0c2a5e-6f5e-4a55-9a0e-7a0d13000013")


def safe_uri(url: str) -> str:
    """Page addresses come from untrusted sites: nothing that could start a new WARC header line survives."""
    return quote(url, safe="!#$%&'()*+,/:;=?@[]~-._")[:8000]


def _z(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _record(headers: list[tuple[str, str]], block: bytes) -> bytes:
    head = "WARC/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers) + f"Content-Length: {len(block)}\r\n\r\n"
    return gzip.compress(head.encode("utf-8") + block + b"\r\n\r\n", 6, mtime=0)


def surt(url: str) -> str:
    u = urlsplit(url)
    host = ",".join(reversed((u.hostname or "").split(".")))
    port = f":{u.port}" if u.port and u.port not in (80, 443) else ""
    return f"{host}{port}){(u.path or '/').lower()}" + (f"?{u.query.lower()}" if u.query else "")


def build(page_url: str, title: str | None, at: datetime, resources: list[tuple[str, str, bytes]], software: str,
          seed: str) -> bytes:
    """resources: (target address, MIME type, bytes); the first one is the page itself."""
    date, ts = _z(at), at.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")
    warc, index = io.BytesIO(), []
    info = f"software: {software}\r\nformat: WARC File Format 1.1\r\ndescription: {NOTE}\r\n".encode("utf-8")
    warc.write(_record([("WARC-Type", "warcinfo"), ("WARC-Record-ID", f"<urn:uuid:{uuid.uuid5(NS, seed + ':info')}>"),
                        ("WARC-Date", date), ("WARC-Filename", "data.warc.gz"),
                        ("Content-Type", "application/warc-fields")], info))
    for n, (uri, mime, data) in enumerate(resources):
        target, digest, offset = safe_uri(uri), "sha256:" + hashlib.sha256(data).hexdigest(), warc.tell()
        warc.write(_record([
            ("WARC-Type", "resource"), ("WARC-Record-ID", f"<urn:uuid:{uuid.uuid5(NS, f'{seed}:{n}')}>"),
            ("WARC-Target-URI", target), ("WARC-Date", date), ("WARC-Block-Digest", digest), ("Content-Type", mime),
        ], data))
        key = surt(target) if target.startswith(("http://", "https://")) else target
        index.append(f"{key} {ts} " + json.dumps({
            "url": target, "mime": mime.split(";")[0], "status": "200", "digest": digest,
            "length": str(warc.tell() - offset), "offset": str(offset), "filename": "data.warc.gz"}))
    pages = [{"format": "json-pages-1.0", "id": "pages", "title": "Captured page"},
             {"id": str(uuid.uuid5(NS, seed + ":page")), "url": safe_uri(page_url), "ts": date, "title": title or ""}]
    parts = [("archive/data.warc.gz", "data.warc.gz", warc.getvalue()),
             ("indexes/index.cdxj", "index.cdxj", ("\n".join(sorted(index)) + "\n").encode("utf-8")),
             ("pages/pages.jsonl", "pages.jsonl",
              ("\n".join(json.dumps(p, ensure_ascii=False) for p in pages) + "\n").encode("utf-8"))]
    package = json.dumps({
        "profile": "data-package", "wacz_version": "1.1.1", "software": software, "created": date,
        "title": "THADAM capture", "description": NOTE, "mainPageUrl": safe_uri(page_url), "mainPageDate": date,
        "resources": [{"name": name, "path": path, "hash": "sha256:" + hashlib.sha256(d).hexdigest(), "bytes": len(d)}
                      for path, name, d in parts]}, indent=2, ensure_ascii=False).encode("utf-8")
    digest = json.dumps({"path": "datapackage.json",
                         "hash": "sha256:" + hashlib.sha256(package).hexdigest()}).encode("utf-8")
    return zip_bytes([("datapackage.json", package), ("datapackage-digest.json", digest)]
                     + [(p, d) for p, _, d in parts], at)


def zip_bytes(files: list[tuple[str, bytes]], at: datetime) -> bytes:
    """A ZIP without compression and with one fixed time: the same files always give the same bytes."""
    buf = io.BytesIO()
    when = max(at.astimezone(timezone.utc).timetuple()[:6], (1980, 1, 1, 0, 0, 0))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, when)
            info.external_attr = 0o444 << 16
            info.create_system = 3
            z.writestr(info, data)
    return buf.getvalue()
