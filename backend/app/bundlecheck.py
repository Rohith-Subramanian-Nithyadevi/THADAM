"""Checks an evidence bundle file (ZIP) without THADAM: Python standard library only (F13, PS (n), DECISIONS C31).

    python bundlecheck.py bundle.zip

What it checks, and names the file when something is wrong:
1. every file in the ZIP is listed in manifest.json and has exactly the listed size and SHA-256; none missing or extra;
2. sha256sums.txt says the same as the manifest (so `sha256sum -c` also works);
3. the archive data.wacz opens and every part inside it matches its own list of hashes;
4. seal.json holds the audit log entry that sealed this manifest, and the entry's own hash is right.

What it cannot check on its own: that the entry is really in THADAM's audit log. Somebody could rebuild the whole
bundle with new hashes. THADAM's own verify (screen or API) compares the seal with the audit log in the database.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import zipfile

MANIFEST, SUMS, SEAL = "manifest.json", "sha256sums.txt", "seal.json"
BUNDLE_SCHEMA = "thadam.evidence-bundle.v1"
SEAL_SCHEMA = "thadam.evidence-seal.v1"
MAX_FILES = 200
MAX_TOTAL = 400 * 1024 * 1024
HEX64 = re.compile(r"^[0-9a-f]{64}$")
EVENT_FIELDS = ("prev_hash", "seq", "occurred_at", "actor_id", "actor_kind", "action", "entity_type", "entity_id")


def canonical(obj) -> bytes:
    """The one way manifest.json and seal.json are written: sorted keys, UTF-8, two-space indent, newline at end."""
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def sums_text(files: list[dict], manifest_sha: str) -> bytes:
    lines = [f"{f['sha256']}  {f['path']}" for f in files] + [f"{manifest_sha}  {MANIFEST}"]
    return ("\n".join(lines) + "\n").encode("utf-8")


def event_hash(ev: dict) -> str:
    """The same calculation as audit.compute_event_hash in the database (migration 0001)."""
    payload_sha = hashlib.sha256(ev["payload_text"].encode("utf-8")).hexdigest()
    row = [ev[k] for k in EVENT_FIELDS] + [payload_sha]
    return hashlib.sha256(json.dumps(row, ensure_ascii=False).encode("utf-8")).hexdigest()


def check_seal(seal, manifest_sha: str) -> str | None:
    """None when the seal fits the manifest; otherwise what is wrong."""
    if not isinstance(seal, dict) or seal.get("schema") != SEAL_SCHEMA or not isinstance(seal.get("event"), dict):
        return "not a THADAM seal"
    if seal.get("manifest_sha256") != manifest_sha:
        return "the seal is for another manifest"
    ev = seal["event"]
    try:
        payload = json.loads(ev["payload_text"])
        if event_hash(ev) != ev["event_hash"]:
            return "the audit entry was changed (its hash does not match)"
    except (KeyError, TypeError, ValueError, AttributeError):
        return "the audit entry cannot be read"
    if payload.get("manifest_sha256") != manifest_sha or ev["action"] != "evidence.sealed":
        return "the audit entry is for another manifest"
    if str(seal.get("bundle_id")) != ev["entity_id"]:
        return "the bundle number does not match the audit entry"
    return None


def _read(z: zipfile.ZipFile, name: str) -> tuple[bytes | None, str | None]:
    try:
        return z.read(name), None
    except (zipfile.BadZipFile, EOFError, OSError, RuntimeError, NotImplementedError, ValueError, zipfile.zlib.error) as exc:
        return None, f"cannot be read ({exc.__class__.__name__}): the bytes were changed"


def check_wacz(data: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            package = z.read("datapackage.json")
            digest = json.loads(z.read("datapackage-digest.json"))
            if digest.get("hash") != "sha256:" + hashlib.sha256(package).hexdigest():
                return "its datapackage.json does not match its digest"
            listed = {r["path"]: r for r in json.loads(package)["resources"]}
            if set(names) != set(listed) | {"datapackage.json", "datapackage-digest.json"}:
                return "its list of parts does not match its content"
            for path, r in listed.items():
                part = z.read(path)
                if r["hash"] != "sha256:" + hashlib.sha256(part).hexdigest() or r["bytes"] != len(part):
                    return f"its part {path} was changed"
    except (zipfile.BadZipFile, KeyError, TypeError, ValueError, EOFError, zipfile.zlib.error, NotImplementedError,
            AttributeError) as exc:
        return f"cannot be opened ({exc.__class__.__name__})"
    return None


def check_zip(source) -> dict:
    """source: path or file object. {valid, problems: [{file, problem}], files_checked, manifest_sha256, seal}"""
    problems: list[dict] = []
    out = {"valid": False, "problems": problems, "files_checked": 0, "manifest_sha256": None, "seal": None}

    def bad(name: str, text: str) -> None:
        problems.append({"file": name, "problem": text})

    try:
        z = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        bad("(the bundle file)", f"not a readable ZIP file ({exc.__class__.__name__})")
        return out
    with z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL:
            bad("(the bundle file)", "too many or too large files for an evidence bundle")
            return out
        for name in sorted({n for n in names if names.count(n) > 1}):
            bad(name, "is in the ZIP more than once")
        if MANIFEST not in names:
            bad(MANIFEST, "missing")
            return out
        raw, err = _read(z, MANIFEST)
        if err:
            bad(MANIFEST, err)
            return out
        out["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
        try:
            manifest = json.loads(raw.decode("utf-8"))
            files = manifest["files"]
            listed = {f["path"]: f for f in files}
            ok = manifest["schema"] == BUNDLE_SCHEMA and len(listed) == len(files) and all(
                isinstance(f["path"], str) and HEX64.match(f["sha256"]) and type(f["size"]) is int for f in files)
        except (ValueError, KeyError, TypeError):
            ok = False
        if not ok:
            bad(MANIFEST, "is not a THADAM evidence manifest, or was changed")
            return out
        for path, f in listed.items():
            if path not in names:
                bad(path, "missing")
                continue
            data, err = _read(z, path)
            if err:
                bad(path, err)
                continue
            out["files_checked"] += 1
            if len(data) != f["size"] or hashlib.sha256(data).hexdigest() != f["sha256"]:
                bad(path, "was changed: its SHA-256 does not match the manifest")
            elif path.endswith(".wacz") and (werr := check_wacz(data)):
                bad(path, werr)
        for name in names:
            if name not in listed and name not in (MANIFEST, SUMS, SEAL):
                bad(name, "is not listed in the manifest")
        data, err = _read(z, SUMS) if SUMS in names else (None, "missing")
        if err or data != sums_text(files, out["manifest_sha256"]):
            bad(SUMS, err or "does not match the manifest")
        data, err = _read(z, SEAL) if SEAL in names else (None, "missing")
        if err:
            bad(SEAL, err)
        else:
            try:
                seal = json.loads(data.decode("utf-8"))
                err = check_seal(seal, out["manifest_sha256"])
                if err is None and canonical(seal) != data:
                    err = "was changed (not in the form THADAM writes)"
            except ValueError:
                seal, err = None, "cannot be read"
            if err:
                # A changed manifest also breaks the seal: say which of the two is the likely cause.
                bad(MANIFEST if err == "the seal is for another manifest" else SEAL,
                    "was changed: it is not the manifest that was sealed"
                    if err == "the seal is for another manifest" else err)
            else:
                out["seal"] = seal
    out["valid"] = not problems
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python bundlecheck.py <bundle.zip>")
        return 2
    r = check_zip(argv[1])
    print(f"files checked: {r['files_checked']}   manifest SHA-256: {r['manifest_sha256']}")
    for p in r["problems"]:
        print(f"PROBLEM  {p['file']}: {p['problem']}")
    print("RESULT: VALID (the files match the manifest and the seal; compare the seal with THADAM's audit log too)"
          if r["valid"] else "RESULT: NOT VALID")
    return 0 if r["valid"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
