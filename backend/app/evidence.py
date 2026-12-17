"""Evidence bundles (F13, PS (n), DECISIONS C31): collect, seal, rebuild and verify.

A bundle is made for one record (one complaint x one website) from facts THADAM already holds; it never visits the
website. It contains the stored files (screenshot, page, text, network log, registration replies, officer files), a
WACZ page archive, plain JSON summaries, and manifest.json, which lists every file with its SHA-256 and the 12 PS (n)
evidence items, each "available" or "not available" with the reason. Nothing is guessed and nothing is left out
silently.

Sealing: the manifest's SHA-256 is written to the hash-chained audit log, then the bundle row is stored (a database
trigger checks the two agree). The ZIP is rebuilt from the blob store on every download and is byte-identical.

Complaint text is never put in a bundle (it can hold other people's personal data); the NCRP number identifies it.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import psycopg

from app import __version__, capture, enrich, intel, review, score, wacz
from app.audit import record_event
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore
from app.bundlecheck import (BUNDLE_SCHEMA, MANIFEST, SEAL, SEAL_SCHEMA, SUMS, canonical, check_seal, check_zip,
                             sums_text)

IST = timezone(timedelta(hours=5, minutes=30), "IST")
SOFTWARE = f"THADAM {__version__}"
Refused = review.Refused

# PS (n), exact names and order.
PS_ITEMS = (
    "Full URL", "Final redirected URL", "Screenshot", "Date and time", "Page title", "Relevant webpage text",
    "Payment method displayed", "Payment gateway/domain", "UPI/payment identifier, where publicly displayed",
    "QR image, where publicly displayed", "Relevant HTML/page metadata, where technically feasible",
    "Source/intelligence database reference")

# capture file kind -> (path in the bundle, role, type)
CAPTURE_FILES = {"screenshot": ("files/screenshot.png", "screenshot", "image/png"),
                 "dom_html": ("files/page.html", "dom_html", "text/html; charset=utf-8"),
                 "visible_text": ("files/page_text.txt", "visible_text", "text/plain; charset=utf-8"),
                 "har": ("files/network_log.har.json", "har", "application/json")}
EXT = {"image/png": "png", "image/jpeg": "jpg", "application/pdf": "pdf"}
PAYMENT_NOT_DONE = "The page was not analysed for payments yet"

README = """THADAM evidence bundle

This bundle holds copies of what THADAM recorded about one website named in one complaint.
manifest.json lists every file with its size and SHA-256, and the 12 evidence items of the problem statement, each
marked available or not available.

To check it:
1. sha256sum -c sha256sums.txt            (any Linux computer), or
2. python bundlecheck.py <this file.zip>  (one file, Python standard library only), or
3. THADAM: Evidence > Verify bundle, which also compares the seal with the audit log.

seal.json is a copy of the audit log entry written when the bundle was sealed.
files/page.html is an untrusted page from a suspicious website: do not open it in a browser.
archive.wacz is a web archive (WACZ 1.1.1) with the rendered page, its text and the screenshot. Images, style sheets
and scripts loaded by the page were not kept.
This bundle is decision support. It is not a certificate under section 63 of the Bharatiya Sakshya Adhiniyam.
"""


def _store(settings) -> BlobStore:
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def _iso(v):
    return v.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if v is not None else None


def _plain(v):
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, datetime):
        return _iso(v)
    if v is None or isinstance(v, (str, int, bool)):
        return v
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


# ------------------------------------------------------------------ gathering the facts

def website_family(conn, ind_id: int) -> tuple[str, str, int | None, list[int]]:
    """(type, value, domain id, ids whose captures count for this website)."""
    typ, value = conn.execute("SELECT type::text, value_norm FROM app.indicator WHERE id = %s", (ind_id,)).fetchone()
    if typ == "url":
        row = conn.execute("SELECT domain_id FROM app.url WHERE indicator_id = %s", (ind_id,)).fetchone()
        return typ, value, row[0] if row else None, [ind_id]
    urls = [r[0] for r in conn.execute("SELECT indicator_id FROM app.url WHERE domain_id = %s", (ind_id,)).fetchall()]
    return typ, value, ind_id, [ind_id] + urls


def best_capture(conn, ids: list[int]) -> tuple[int | None, int | None]:
    """(capture used, latest capture). Used = the latest visit that has a screenshot, else the latest visit."""
    latest = conn.execute("SELECT c.id FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
                          "WHERE j.indicator_id = ANY(%s) ORDER BY c.id DESC LIMIT 1", (ids,)).fetchone()
    shot = conn.execute("SELECT c.id FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
                        "WHERE j.indicator_id = ANY(%s) AND c.screenshot_sha256 IS NOT NULL ORDER BY c.id DESC LIMIT 1",
                        (ids,)).fetchone()
    return (shot or latest or (None,))[0], (latest or (None,))[0]


def capture_facts(conn, capture_id: int) -> dict:
    r = conn.execute(
        "SELECT c.id, c.input_url, c.final_url, c.outcome::text, c.outcome_confidence, c.outcome_detail, c.http_status, "
        "c.started_at, c.finished_at, c.page_title, c.elements, c.third_party_domains, c.tls, c.tool_versions, p.name "
        "FROM app.capture c JOIN cfg.persona p ON p.id = c.persona_id WHERE c.id = %s", (capture_id,)).fetchone()
    hops = conn.execute("SELECT hop_no, url, status, location, host(ip) FROM app.capture_hop WHERE capture_id = %s "
                        "ORDER BY hop_no", (capture_id,)).fetchall()
    blocked = conn.execute("SELECT method, url, reason FROM app.blocked_request WHERE capture_id = %s ORDER BY id",
                           (capture_id,)).fetchall()
    return _plain({
        "capture_id": r[0], "input_url": r[1], "final_url": r[2], "outcome": r[3],
        "outcome_label": capture.OUTCOME_LABELS[r[3]], "outcome_confidence": r[4], "outcome_detail": r[5],
        "http_status": r[6], "started_at": r[7], "finished_at": r[8], "page_title": r[9], "elements": r[10],
        "third_party_hosts": r[11] or [], "tls": r[12], "tool_versions": r[13], "persona": r[14],
        "redirect_steps": [dict(zip(("no", "url", "status", "location", "ip"), h)) for h in hops],
        "blocked_requests": [dict(zip(("method", "url", "reason"), b)) for b in blocked]})


def payment_facts(conn, capture_id: int | None) -> dict | None:
    """What the payment analysis (F17) found on this visit. None = not analysed."""
    from app import payflow

    return payflow.bundle_facts(conn, capture_id)


def source_facts(conn, record_id: int, ind_id: int, domain_id: int | None) -> dict:
    ack, name, sha, uploaded = conn.execute(
        "SELECT c.ncrp_ack_no, b.file_name, encode(b.file_sha256, 'hex'), b.uploaded_at FROM app.record r "
        "JOIN app.complaint c ON c.id = r.complaint_id JOIN app.batch b ON b.id = r.batch_id WHERE r.id = %s",
        (record_id,)).fetchone()
    ids = [ind_id] + ([domain_id] if domain_id and domain_id != ind_id else [])
    statuses = conn.execute(
        "SELECT i.value_norm, f.status::text, f.source, f.reason, f.valid_from FROM app.indicator_status_fact f "
        "JOIN app.indicator i ON i.id = f.indicator_id WHERE f.indicator_id = ANY(%s) AND f.valid_to IS NULL "
        "ORDER BY f.id", (ids,)).fetchall()
    check = conn.execute("SELECT checked_at, state::text, reason_en, sources, related, prior_complaints, prior_actions "
                         "FROM app.intel_check WHERE indicator_id = %s ORDER BY id DESC LIMIT 1", (domain_id,)).fetchone()
    return _plain({
        "complaint_source": {"ncrp_ack_no": ack, "file_name": name, "file_sha256": sha, "received_at": uploaded},
        "statuses": [dict(zip(("value", "status", "source", "reason", "since"), s)) for s in statuses],
        "blacklist_check": dict(zip(("checked_at", "state", "reason", "sources", "related", "previous_complaints",
                                     "previous_actions"), check)) if check else None,  # F16, PS (f)
        "domain_intelligence": enrich.profile_for(conn, domain_id) if domain_id else None})


def _item(no: int, value=None, files=(), reason: str | None = None) -> dict:
    ok = value not in (None, "", []) or bool(files)
    out = {"no": no, "name": PS_ITEMS[no - 1], "status": "available" if ok else "not available",
           "value": value if ok else None, "files": list(files)}
    if not ok:
        out["reason"] = reason or "Not recorded"
    return out


def ps_items(website: str, cap: dict | None, paths: dict[str, str], pay: dict | None, sources: dict) -> list[dict]:
    """The 12 PS (n) items. paths: role -> path in the bundle."""
    if cap is None:
        why = "The website has not been visited yet"
    elif cap["final_url"] is None:
        why = f"The visit did not reach a page: {cap['outcome_label']}"
    else:
        why = None

    def files(*roles):
        return [paths[r] for r in roles if r in paths]

    payment = pay or {}
    pay_why = why or (PAYMENT_NOT_DONE if pay is None else None)
    refs = ["NCRP file: " + sources["complaint_source"]["ncrp_ack_no"]]
    refs += sorted({f"{s['status']}: {s['source']}" for s in sources["statuses"]})
    if sources.get("blacklist_check"):
        refs.append(f"Blacklist check: {intel.STATES[sources['blacklist_check']['state']]}")
    refs += [r for r, role in (("RDAP reply", "raw_rdap"), ("WHOIS reply", "raw_whois")) if role in paths]
    when = None
    if cap is not None:
        started = datetime.fromisoformat(cap["started_at"])
        when = {"utc": cap["started_at"], "ist": started.astimezone(IST).strftime("%d-%m-%Y %H:%M:%S IST")}
    return [
        _item(1, (cap or {}).get("input_url") or website),
        _item(2, (cap or {}).get("final_url"), reason=why),
        _item(3, files=files("screenshot"), reason=why or "No screenshot was taken"),
        _item(4, when, reason=why),
        _item(5, (cap or {}).get("page_title"), reason=why or "The page has no title"),
        _item(6, files=files("visible_text"), reason=why or "No text was saved"),
        _item(7, payment.get("methods"), reason=pay_why or "No payment method was found on the page"),
        _item(8, payment.get("gateways"), reason=pay_why or "No payment gateway was found on the page"),
        _item(9, payment.get("identifiers"), reason=pay_why or "No payment identifier was displayed on the page"),
        _item(10, files=[p for r, p in sorted(paths.items()) if r.startswith("qr_image")], reason=pay_why or "No QR code was displayed on the page"),
        _item(11, files=files("dom_html", "capture_facts", "har"), reason=why) if cap is not None
        else _item(11, reason=why),
        _item(12, refs, files("sources", "raw_rdap", "raw_whois")),
    ]


# ------------------------------------------------------------------ making a bundle

def create(conn: psycopg.Connection, settings, record_id: int, user_id, now: datetime | None = None) -> int:
    """Collect, store and seal one bundle in the caller's transaction. Returns its id."""
    now = now or datetime.now(timezone.utc)
    row = conn.execute("SELECT r.indicator_id, c.is_synthetic FROM app.record r JOIN app.complaint c "
                       "ON c.id = r.complaint_id WHERE r.id = %s", (record_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    ind_id, synthetic = row
    typ, website, domain_id, ids = website_family(conn, ind_id)
    store = _store(settings)
    files: list[dict] = []
    paths: dict[str, str] = {}

    def add(path: str, role: str, mime: str, sha: str, size: int) -> None:
        files.append({"path": path, "role": role, "mime": mime, "sha256": sha, "size": size})
        paths.setdefault(role, path)

    def add_bytes(path: str, role: str, mime: str, data: bytes) -> str:
        ref = store.put(conn, data, component="evidence")
        add(path, role, mime, ref.sha256, ref.size)
        return ref.sha256

    def stored(sha: bytes | None, path: str, role: str, mime: str) -> bytes | None:
        """Copy in a file that is already stored, after hashing it again."""
        if sha is None:
            return None
        try:
            data = b"".join(store.read_verified(bytes(sha).hex()))
        except (BlobMissing, BlobCorrupt):
            raise Refused(500, "stored_evidence_damaged") from None
        add(path, role, mime, bytes(sha).hex(), len(data))
        return data

    cap_id, latest_id = best_capture(conn, ids)
    cap, wacz_sha = None, None
    if cap_id is not None:
        cap = capture_facts(conn, cap_id)
        content = {}
        kinds = dict(conn.execute("SELECT DISTINCT ON (kind) kind::text, sha256 FROM app.capture_artifact "
                                  "WHERE capture_id = %s ORDER BY kind, sha256", (cap_id,)).fetchall())
        for kind, (path, role, mime) in CAPTURE_FILES.items():
            content[kind] = stored(kinds.get(kind), path, role, mime)
        add_bytes("files/capture.json", "capture_facts", "application/json", canonical(cap))
        if content["dom_html"] is not None:
            url = cap["final_url"] or cap["input_url"]
            parts = [(url, "text/html; charset=utf-8", content["dom_html"])]
            if content["visible_text"] is not None:
                parts.append(("urn:text:" + url, "text/plain; charset=utf-8", content["visible_text"]))
            if content["screenshot"] is not None:
                parts.append(("urn:view:" + url, "image/png", content["screenshot"]))
            wacz_sha = add_bytes("archive.wacz", "wacz", "application/wacz", wacz.build(
                url, cap["page_title"], datetime.fromisoformat(cap["started_at"]), parts, SOFTWARE, f"capture:{cap_id}"))

    if domain_id is not None:
        raw = conn.execute("SELECT raw_rdap_sha256, raw_whois_sha256 FROM app.registration_snapshot "
                           "WHERE domain_id = %s ORDER BY id DESC LIMIT 1", (domain_id,)).fetchone()
        if raw:
            stored(raw[0], "sources/registration_rdap.json", "raw_rdap", "application/json")
            stored(raw[1], "sources/registration_whois.txt", "raw_whois", "text/plain")
    sources = source_facts(conn, record_id, ind_id, domain_id)
    add_bytes("sources/sources.json", "sources", "application/json", canonical(sources))

    scored = score.latest(conn, ind_id)
    if scored is not None:
        add_bytes("analysis/score.json", "score", "application/json", canonical(_plain(scored)))
        stored(bytes.fromhex(scored["inputs_sha256"]), "analysis/score_inputs.json", "score_inputs", "application/json")
    rec = _plain(review.view(conn, record_id))
    add_bytes("analysis/review.json", "review", "application/json", canonical(rec))
    pay = payment_facts(conn, cap_id)
    if pay is not None:
        add_bytes("analysis/payment.json", "payment", "application/json", canonical(_plain(pay)))
        for k, sha in enumerate(pay["qr_files"], 1):
            stored(bytes.fromhex(sha), f"files/qr_{k:02d}.png", "qr_image" + ("" if k == 1 else f"_{chr(96 + k)}"), "image/png")
    n = 0
    for sha in sorted({e for d in rec["decisions"] for e in d["evidence"]}):
        n += 1
        mime = conn.execute("SELECT mime FROM app.artifact_blob WHERE sha256 = %s", (bytes.fromhex(sha),)).fetchone()[0]
        stored(bytes.fromhex(sha), f"officer/file_{n:02d}.{EXT.get(mime, 'bin')}", "officer_file", mime)
    add_bytes("readme.txt", "readme", "text/plain", README.encode("utf-8"))

    bundle_id = conn.execute("SELECT nextval('app.evidence_bundle_id_seq')").fetchone()[0]
    manifest = {
        "schema": BUNDLE_SCHEMA, "bundle_id": bundle_id, "software": SOFTWARE,
        "label": "SYNTHETIC test data" if synthetic else None,
        "created_at": {"utc": _iso(now), "ist": now.astimezone(IST).strftime("%d-%m-%Y %H:%M:%S IST")},
        "record": {"record_id": record_id, "ncrp_ack_no": rec["complaint"]["ncrp_ack_no"], "website_type": typ,
                   "website": website, "review_state": rec["state"], "approval": rec["approval"]["state"]},
        "capture": None if cap is None else {"capture_id": cap_id, "outcome": cap["outcome_label"],
                                             "is_latest_visit": cap_id == latest_id},
        "ps_items": ps_items(website, cap, paths, pay, sources),
        "not_included": ["Complaint text (it can contain personal data; use the NCRP number)",
                         "Section 63(4)(c) certificate (a DRAFT is made separately for counsel; it is not part of the sealed bundle)"],
        "files": sorted(files, key=lambda f: f["path"]),
    }
    raw_manifest = canonical(manifest)
    ref = store.put(conn, raw_manifest, component="evidence")
    seq, _ = record_event(conn, action="evidence.sealed", entity_type="evidence_bundle", entity_id=bundle_id,
                          actor_id=user_id, payload={
                              "manifest_sha256": ref.sha256, "record_id": record_id, "capture_id": cap_id,
                              "files": len(files),
                              "not_available": [i["no"] for i in manifest["ps_items"] if i["status"] != "available"]})
    conn.execute("INSERT INTO app.evidence_bundle (id, record_id, capture_id, manifest_sha256, wacz_sha256, created_by, "
                 "audit_seq) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                 (bundle_id, record_id, cap_id, bytes.fromhex(ref.sha256),
                  bytes.fromhex(wacz_sha) if wacz_sha else None, user_id, seq))
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO app.bundle_file (bundle_id, path_in_bundle, sha256, role) VALUES (%s, %s, %s, %s)",
                        [(bundle_id, f["path"], bytes.fromhex(f["sha256"]), f["role"]) for f in files])
    return bundle_id


# ------------------------------------------------------------------ reading

def row(conn, bundle_id: int):
    return conn.execute("SELECT b.id, b.record_id, b.capture_id, encode(b.manifest_sha256, 'hex'), "
                        "encode(b.wacz_sha256, 'hex'), u.username, b.created_at, b.audit_seq FROM app.evidence_bundle b "
                        "JOIN app.app_user u ON u.id = b.created_by WHERE b.id = %s", (bundle_id,)).fetchone()


def manifest_of(conn, settings, bundle_id: int) -> dict:
    """The manifest, read from the blob store and hashed again. Raises BlobMissing / BlobCorrupt."""
    return json.loads(b"".join(_store(settings).read_verified(row(conn, bundle_id)[3])))


def seal_of(conn, bundle_id: int) -> dict | None:
    """The seal as stored in the audit log (read from the database, never from the bundle)."""
    r = conn.execute(
        "SELECT encode(b.manifest_sha256, 'hex'), e.seq, encode(e.prev_hash, 'hex'), "
        "to_char(e.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'), e.actor_id::text, e.actor_kind, "
        "e.action, e.entity_type, e.entity_id, e.payload::text, encode(e.event_hash, 'hex') "
        "FROM app.evidence_bundle b JOIN audit.event e ON e.seq = b.audit_seq WHERE b.id = %s", (bundle_id,)).fetchone()
    if r is None:
        return None
    return {"schema": SEAL_SCHEMA, "bundle_id": bundle_id, "manifest_sha256": r[0],
            "event": dict(zip(("seq", "prev_hash", "occurred_at", "actor_id", "actor_kind", "action", "entity_type",
                               "entity_id", "payload_text", "event_hash"), r[1:]))}


def zip_of(conn, settings, bundle_id: int) -> bytes:
    """Rebuild the ZIP from the blob store. Raises BlobMissing / BlobCorrupt if a stored file is damaged."""
    b = row(conn, bundle_id)
    store = _store(settings)
    raw = b"".join(store.read_verified(b[3]))
    manifest = json.loads(raw)
    files = [(f["path"], b"".join(store.read_verified(f["sha256"]))) for f in manifest["files"]]
    files += [(MANIFEST, raw), (SUMS, sums_text(manifest["files"], b[3])), (SEAL, canonical(seal_of(conn, bundle_id)))]
    return wacz.zip_bytes(files, b[6])


# ------------------------------------------------------------------ verifying

def _chain(conn, to_seq: int) -> str | None:
    valid, _, broken, problem = conn.execute("SELECT valid, checked, first_broken_seq, problem "
                                             "FROM audit.verify_chain(1, %s)", (to_seq,)).fetchone()
    return None if valid else f"audit log entry {broken}: {problem}"


def verify_stored(conn, settings, bundle_id: int) -> dict:
    """Re-hash every stored file of a bundle, and compare manifest, database rows, seal and audit chain."""
    b = row(conn, bundle_id)
    store, problems = _store(settings), []

    def bad(name, text):
        problems.append({"file": name, "problem": text})

    checked, manifest = 0, None
    try:
        raw = b"".join(store.read_verified(b[3]))
        manifest = json.loads(raw)
    except BlobMissing:
        bad(MANIFEST, "missing from the file store")
    except BlobCorrupt:
        bad(MANIFEST, "was changed: its SHA-256 does not match the sealed value")
    for f in (manifest or {}).get("files", []):
        try:
            store.check(f["sha256"])
            checked += 1
        except BlobMissing:
            bad(f["path"], "missing from the file store")
        except BlobCorrupt:
            bad(f["path"], "was changed: its SHA-256 does not match the manifest")
    rows = conn.execute("SELECT path_in_bundle, encode(sha256, 'hex') FROM app.bundle_file WHERE bundle_id = %s",
                        (bundle_id,)).fetchall()
    if manifest is not None and dict(rows) != {f["path"]: f["sha256"] for f in manifest["files"]}:
        bad("(database)", "the list of files in the database does not match the manifest")
    if (err := check_seal(seal_of(conn, bundle_id), b[3])) is not None:
        bad(SEAL, err)
    chain = _chain(conn, b[7])
    if chain:
        bad("(audit log)", chain)
    return {"valid": not problems, "problems": problems, "files_checked": checked, "manifest_sha256": b[3],
            "bundle_id": bundle_id, "audit_seq": b[7]}


def verify_upload(conn, source) -> dict:
    """Check a bundle file someone holds: the file itself, then its seal against THADAM's audit log."""
    r = check_zip(source)
    out = {"valid": False, "problems": r["problems"], "files_checked": r["files_checked"],
           "manifest_sha256": r["manifest_sha256"], "bundle_id": None, "audit_seq": None}
    if not r["valid"]:
        return out
    claimed = r["seal"]["bundle_id"]
    known = seal_of(conn, claimed) if type(claimed) is int and 0 < claimed < 2**63 else None
    if known is None or known != r["seal"]:
        out["problems"].append({"file": SEAL, "problem": "this seal is not in THADAM's audit log: "
                                                         "the bundle was not made by this system, or was rebuilt"})
        return out
    chain = _chain(conn, known["event"]["seq"])
    if chain:
        out["problems"].append({"file": "(audit log)", "problem": chain})
        return out
    return {**out, "valid": True, "bundle_id": claimed, "audit_seq": known["event"]["seq"]}


