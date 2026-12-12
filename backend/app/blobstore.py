"""Content-addressed file store (F04). DATABASE_DESIGN §4.4 and §9.

A file is named by the SHA-256 of its bytes: `<root>/sha256/ab/cd/<64 hex>`. Storing the same bytes twice
keeps one file. Files are written once and made read-only; every read re-hashes the file, so a changed
byte is found (it cannot be prevented: anyone with access to the Docker volume could still change a file).

Writing (put):
  1. stream into a temp file under <root>/tmp (same disk), hashing as it goes, refusing more than max_bytes;
  2. fsync; work out the type from the first bytes;
  3. if a file with that hash exists, re-hash it: equal -> drop the temp file; different -> BlobCorrupt
     (the existing file is left as it is, for investigation);
  4. otherwise make the temp file read-only and hard-link it into place (fails if another writer won the
     race, which is fine: same bytes), then remove the temp name and fsync the folder;
  5. insert the app.artifact_blob row in the caller's transaction (ON CONFLICT DO NOTHING).
A crash between 4 and 5 leaves a file with no row; check_all() lists it and the next put of the same bytes
adds the row.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import uuid
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import BinaryIO

import psycopg

from app.audit import record_event

CHUNK = 1024 * 1024
HEX64 = re.compile(r"^[0-9a-f]{64}$")
COMPONENT = re.compile(r"^[a-z][a-z_]{1,31}$")


class BlobError(Exception):
    pass


class BlobTooLarge(BlobError):
    pass


class BlobCorrupt(BlobError):
    """The bytes on disk no longer match their SHA-256 name."""


class BlobMissing(BlobError):
    pass


@dataclass(frozen=True)
class BlobRef:
    sha256: str
    size: int
    mime: str
    created: bool  # False when the same bytes were already stored


# ------------------------------------------------------------------ type from the bytes

_OOXML = {"word/": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "xl/": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          "ppt/": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


def sniff(head: bytes, path: str | None = None) -> str:
    """Type of a file from its first bytes (and, for ZIP files, its member names). Our own small table:
    only the types THADAM stores. Anything else is application/octet-stream."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x1f\x8b"):
        return "application/gzip"
    if head.startswith(b"PK\x03\x04"):
        if path:
            try:
                with zipfile.ZipFile(path) as z:
                    names = z.namelist()
                if "datapackage.json" in names:
                    return "application/wacz"
                if "[Content_Types].xml" in names:
                    for prefix, mime in _OOXML.items():
                        if any(n.startswith(prefix) for n in names):
                            return mime
            except zipfile.BadZipFile:
                return "application/octet-stream"
        return "application/zip"
    if not head or b"\x00" in head:
        return "application/octet-stream"
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(head) - 4:  # not just a character cut at the end of the sample
            return "application/octet-stream"
        text = head[:exc.start].decode("utf-8")
    start = text.lstrip("﻿ \t\r\n").lower()
    if start.startswith(("<!doctype html", "<html", "<head", "<body")):
        return "text/html"
    if start.startswith(("{", "[")):
        return "application/json"
    return "text/plain"


# ------------------------------------------------------------------ the store

def _check_hex(sha_hex: str) -> str:
    if not isinstance(sha_hex, str) or not HEX64.match(sha_hex):
        raise ValueError("a blob is named by 64 lowercase hex characters")
    return sha_hex


def _hash_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _fsync_dir(path: str) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class BlobStore:
    def __init__(self, root: str, *, max_bytes: int):
        self.root = os.path.abspath(root)
        self.max_bytes = max_bytes

    def relpath(self, sha_hex: str) -> str:
        _check_hex(sha_hex)
        return f"sha256/{sha_hex[:2]}/{sha_hex[2:4]}/{sha_hex}"

    def path(self, sha_hex: str) -> str:
        return os.path.join(self.root, self.relpath(sha_hex))

    # -------------------------------------------------------------- write

    def put(self, conn: psycopg.Connection, data: bytes | BinaryIO, *, component: str) -> BlobRef:
        if not COMPONENT.match(component or ""):
            raise ValueError("component: 2-32 lowercase letters or _, e.g. 'capture'")
        stream = _as_stream(data)
        tmp_dir = os.path.join(self.root, "tmp")
        os.makedirs(tmp_dir, mode=0o750, exist_ok=True)
        tmp = os.path.join(tmp_dir, f"{uuid.uuid4().hex}.part")
        h, size, head = hashlib.sha256(), 0, b""
        try:
            with open(tmp, "xb") as out:
                while chunk := stream.read(CHUNK):
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise BlobTooLarge(f"larger than the limit of {self.max_bytes} bytes")
                    if len(head) < 4096:
                        head += chunk[:4096 - len(head)]
                    h.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            sha_hex = h.hexdigest()
            mime = sniff(head, tmp)
            final = self.path(sha_hex)
            created = False
            if os.path.exists(final):
                self._verify_existing(final, sha_hex)
            else:
                os.makedirs(os.path.dirname(final), mode=0o750, exist_ok=True)
                os.chmod(tmp, 0o444)
                try:
                    os.link(tmp, final)  # never replaces an existing file
                    created = True
                except FileExistsError:  # another writer stored the same bytes first
                    self._verify_existing(final, sha_hex)
                _fsync_dir(os.path.dirname(final))
        finally:
            # Remove only the temp *name*. Never chmod it: after os.link it is the same file as the stored
            # one. Removing a name needs write access to the folder, not to the file.
            if os.path.exists(tmp):
                os.remove(tmp)
        conn.execute(
            "INSERT INTO app.artifact_blob (sha256, size_bytes, mime, storage_path, created_by_component) "
            # No conflict target: storage_path is derived from sha256 (CHECK path_matches_hash), so a clash on
            # either unique key is the same file. With a target, two parallel writers could still fail on the
            # storage_path index (found in the F05 full run: 3 of 3 runs of the parallel-write test).
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (bytes.fromhex(sha_hex), size, mime, self.relpath(sha_hex), component))
        return BlobRef(sha_hex, size, mime, created)

    @staticmethod
    def _verify_existing(final: str, sha_hex: str) -> None:
        if _hash_file(final) != sha_hex:
            raise BlobCorrupt(f"stored file {sha_hex} does not match its hash; left untouched")

    # -------------------------------------------------------------- read

    def check(self, sha_hex: str) -> None:
        """Re-hash the stored file. Raises BlobMissing or BlobCorrupt."""
        path = self.path(sha_hex)
        if not os.path.isfile(path):
            raise BlobMissing(sha_hex)
        if _hash_file(path) != sha_hex:
            raise BlobCorrupt(sha_hex)

    def read_verified(self, sha_hex: str) -> Iterator[bytes]:
        """Yield the file in chunks while hashing it again. If the bytes do not match at the end, raise
        BlobCorrupt (the caller must treat what was already sent as invalid)."""
        path = self.path(sha_hex)
        h = hashlib.sha256()
        try:
            f = open(path, "rb")
        except FileNotFoundError:
            raise BlobMissing(sha_hex) from None
        with f:
            while chunk := f.read(CHUNK):
                h.update(chunk)
                yield chunk
        if h.hexdigest() != sha_hex:
            raise BlobCorrupt(sha_hex)


def _as_stream(data: bytes | BinaryIO) -> BinaryIO:
    if isinstance(data, (bytes, bytearray, memoryview)):
        import io

        return io.BytesIO(bytes(data))
    return data


# ------------------------------------------------------------------ whole-store check

@dataclass
class CheckReport:
    rows: int = 0
    checked: int = 0
    missing: list[str] = field(default_factory=list)
    corrupt: list[str] = field(default_factory=list)
    writable: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)

    def problems(self) -> int:
        return len(self.missing) + len(self.corrupt) + len(self.writable) + len(self.orphans)


def check_all(settings, *, sample_percent: int = 5, rng: random.Random | None = None) -> CheckReport:
    """Compare the blob folder with app.artifact_blob. Every row: file exists and is read-only.
    A sample (sample_percent of rows, at least one) is re-hashed. Files with no row are listed.
    Writes one blob.check audit event with the counts."""
    from app.db import connect

    if not 1 <= sample_percent <= 100:
        raise ValueError("sample_percent must be 1-100")
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    report = CheckReport()
    with connect(settings, "thadam-blobcheck") as conn:
        known = sorted(bytes(r[0]).hex() for r in conn.execute("SELECT sha256 FROM app.artifact_blob"))
        report.rows = len(known)
        to_hash = set(known)
        if sample_percent < 100 and known:
            k = max(1, len(known) * sample_percent // 100)
            to_hash = set((rng or random.SystemRandom()).sample(known, k))
        for sha_hex in known:
            path = store.path(sha_hex)
            if not os.path.isfile(path):
                report.missing.append(sha_hex)
                continue
            if os.stat(path).st_mode & 0o222:
                report.writable.append(sha_hex)
            if sha_hex in to_hash:
                report.checked += 1
                if _hash_file(path) != sha_hex:
                    report.corrupt.append(sha_hex)
        known_set = set(known)
        base = os.path.join(store.root, "sha256")
        for dirpath, _dirs, files in os.walk(base):
            for name in files:
                if HEX64.match(name) and name not in known_set:
                    report.orphans.append(name)
                elif not HEX64.match(name):
                    report.orphans.append(os.path.relpath(os.path.join(dirpath, name), store.root))
        report.orphans.sort()
        record_event(conn, action="blob.check", entity_type="blob_store", entity_id="all", payload={
            "rows": report.rows, "hashed": report.checked, "sample_percent": sample_percent,
            "missing": len(report.missing), "corrupt": len(report.corrupt),
            "writable": len(report.writable), "orphans": len(report.orphans)})
        conn.commit()
    return report


def main() -> None:
    import argparse
    import sys

    from app.config import get_settings

    ap = argparse.ArgumentParser(description="Check the evidence file store against the database.")
    ap.add_argument("--sample", type=int, default=5, help="percent of files to re-hash (default 5)")
    ap.add_argument("--full", action="store_true", help="re-hash every file")
    a = ap.parse_args()
    r = check_all(get_settings(), sample_percent=100 if a.full else a.sample)
    print(f"Files recorded: {r.rows}. Re-hashed: {r.checked}.")
    for label, items in (("Missing (row, no file)", r.missing), ("Changed (hash does not match)", r.corrupt),
                         ("Not read-only", r.writable), ("No row (orphan)", r.orphans)):
        print(f"{label}: {len(items)}")
        for item in items[:50]:
            print(f"  {item}")
    print("Result: OK" if r.problems() == 0 else f"Result: {r.problems()} problem(s)")
    sys.exit(0 if r.problems() == 0 else 1)


if __name__ == "__main__":
    main()
