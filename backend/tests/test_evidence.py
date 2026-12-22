"""F13 evidence bundles (PS (n)): content, "not available" items, seal, verify, one changed byte, roles.

Facts come from a fake capture service (tests/test_capture_flow.py); everything is SYNTHETIC.
"""

import gzip
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest

from app import bundlecheck, evidence, score, wacz
from tests.authhelp import API, events, login, make_user
from tests.test_capture_flow import PNG, FakeBus, fake_visit, queued, run_tick, settings, store  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401 (fixtures)
from tests.test_intake import q
from tools import scratch_db

URL = "https://quickprofit-trade.test/join"
PS_N = ["Full URL", "Final redirected URL", "Screenshot", "Date and time", "Page title", "Relevant webpage text",
        "Payment method displayed", "Payment gateway/domain", "UPI/payment identifier, where publicly displayed",
        "QR image, where publicly displayed", "Relevant HTML/page metadata, where technically feasible",
        "Source/intelligence database reference"]


def record_id(db, value=URL):
    return q(db, "SELECT r.id FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id "
                 "WHERE i.value_norm = %s", value)[0][0]


@pytest.fixture()
def visited(queued, settings):  # noqa: F811
    bus = FakeBus()
    for _ in range(4):
        run_tick(settings, bus)
        for job in bus.jobs:
            fake_visit(settings, bus, job, title="SYNTHETIC quick profit",
                       text="Pay to SYNTHETIC", final=job["url"] + "?r=1")
        bus.jobs.clear()
    run_tick(settings, bus)
    score.tick(settings, store(settings))
    return queued


def make(client, rid):
    r = client.post(f"{API}/records/{rid}/evidence-bundles")
    assert r.status_code == 201, r.text
    return r.json()


def zipped(client, bid) -> bytes:
    r = client.get(f"{API}/evidence-bundles/{bid}/download")
    assert r.status_code == 200, r.text
    return r.content


def rezip(data, change=None, drop=(), extra=()):
    """The same ZIP with one file's bytes replaced, files dropped or added."""
    src, buf = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in src.namelist():
            if n in drop:
                continue
            body = src.read(n)
            if change and n == change[0]:
                body = change[1](body)
            z.writestr(n, body)
        for n, body in extra:
            z.writestr(n, body)
    return buf.getvalue()


def flip(at):
    return lambda b: b[:at] + bytes([b[at] ^ 1]) + b[at + 1:]


# ------------------------------------------------------------------ what is inside

def test_bundle_lists_all_12_ps_items_in_order(visited, client, db):
    got = make(client, record_id(db))
    m = got["manifest"]
    assert [i["name"] for i in m["ps_items"]] == PS_N
    assert [i["no"] for i in m["ps_items"]] == list(range(1, 13))
    by = {i["no"]: i for i in m["ps_items"]}
    assert by[1]["value"] == URL and by[2]["value"] == URL + "?r=1"
    assert by[3]["files"] == ["files/screenshot.png"] and by[6]["files"] == ["files/page_text.txt"]
    assert by[4]["value"] == {"utc": "2026-12-13T10:00:00Z", "ist": "13-12-2026 15:30:00 IST"}
    assert by[5]["value"] == "SYNTHETIC quick profit"
    assert set(by[11]["files"]) == {"files/page.html", "files/capture.json", "files/network_log.har.json"}
    assert by[12]["value"][0].startswith("NCRP file: SYNTHETIC-") and by[12]["files"] == ["sources/sources.json"]
    for i in m["ps_items"]:                       # every item is either there or says why not
        assert (i["status"] == "available") == bool(i["value"] or i["files"])
        assert (i["status"] == "not available") == bool(i.get("reason"))
    assert m["label"] == "SYNTHETIC test data"


def test_the_blacklist_answer_is_a_source_reference(visited, client, settings, db):
    from app import intel

    intel.tick(settings, None, lambda *a: ("timeout", "no answer", None))  # no usable list: the answer is Unknown
    got = make(client, record_id(db))
    item = got["manifest"]["ps_items"][11]
    assert "Blacklist check: Unknown" in item["value"]
    facts = json.loads(zipfile.ZipFile(io.BytesIO(zipped(client, got["bundle"]["id"]))).read("sources/sources.json"))
    assert facts["blacklist_check"]["state"] == "unknown"
    assert [x["current"] for x in facts["blacklist_check"]["sources"]] in ([], [False])


def test_files_are_the_captured_bytes_and_hashes_are_right(visited, client, db):
    got = make(client, record_id(db))
    z = zipfile.ZipFile(io.BytesIO(zipped(client, got["bundle"]["id"])))
    assert z.read("files/screenshot.png") == PNG
    assert z.read("files/page_text.txt") == b"Pay to SYNTHETIC"
    listed = {f["path"]: f for f in got["manifest"]["files"]}
    assert set(z.namelist()) == set(listed) | {"manifest.json", "sha256sums.txt", "seal.json"}
    for path, f in listed.items():
        assert hashlib.sha256(z.read(path)).hexdigest() == f["sha256"] and len(z.read(path)) == f["size"]
    assert json.loads(z.read("analysis/score.json"))["red_flags"] >= 0
    assert "narrative" not in " ".join(z.namelist())
    for n in z.namelist():                        # complaint text never goes in
        assert b"They sent" not in z.read(n)


def test_not_visited_means_not_available_with_the_reason(queued, client, db):
    m = make(client, record_id(db))["manifest"]
    by = {i["no"]: i for i in m["ps_items"]}
    assert by[1]["value"] == URL
    for no in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
        assert by[no]["status"] == "not available" and "not been visited" in by[no]["reason"], no
    assert by[12]["status"] == "available" and m["capture"] is None


def test_a_failed_visit_is_named_not_hidden(queued, client, settings, db):
    bus = FakeBus()
    run_tick(settings, bus)
    for job in bus.jobs:
        fake_visit(settings, bus, job, status=None, nav_error="net::ERR_NAME_NOT_RESOLVED",
                   tamper=lambda out, meta: [(out / f"{meta[k]['name']}").unlink() or meta.pop(k) for k in list(meta)],
                   proxy_log=[{"host": "x", "port": 443, "outcome": "dns_failed", "method": "CONNECT"}])
    run_tick(settings, bus)
    m = make(client, record_id(db))["manifest"]
    by = {i["no"]: i for i in m["ps_items"]}
    assert by[3]["status"] == "not available" and "did not reach a page" in by[3]["reason"]
    assert by[4]["status"] == "available"                      # the time of the failed visit is a fact


def test_a_later_failed_visit_does_not_replace_the_good_evidence(visited, client, settings, db):
    rid = record_id(db)
    ind = q(db, "SELECT indicator_id FROM app.record WHERE id = %s", rid)[0][0]
    good = make(client, rid)["manifest"]["capture"]
    q_job = ("INSERT INTO app.capture_job (indicator_id, target_url, persona_id, reason, idempotency_key, token, state) "
             "SELECT %s, %s, min(id), 'analyst_request', 'SYNTHETIC-late', 'SYNTHETIC_late_token', 'done' "
             "FROM cfg.persona RETURNING id, persona_id")
    with scratch_db.connect("thadam_owner", db) as c:
        job, persona = c.execute(q_job, (ind, URL)).fetchone()
        c.execute("INSERT INTO app.capture (job_id, input_url, outcome, outcome_confidence, started_at, finished_at, "
                  "tool_versions, persona_id) VALUES (%s, %s, 'timeout', 'confirmed', now(), now(), '{}', %s)",
                  (job, URL, persona))
        c.commit()
    m = make(client, rid)["manifest"]
    assert m["capture"]["capture_id"] == good["capture_id"] and m["capture"]["is_latest_visit"] is False


def test_officer_evidence_goes_in(visited, client, db):
    rid = record_id(db)
    sha = client.post(f"{API}/evidence-files", content=b"%PDF-1.4 SYNTHETIC", headers={"X-File-Name": "a.pdf"}
                      ).json()["sha256"]
    client.post(f"{API}/records/{rid}/decisions", json={"action": "record_evidence", "evidence": [sha]})
    m = make(client, rid)["manifest"]
    assert [f["sha256"] for f in m["files"] if f["path"] == "officer/file_01.pdf"] == [sha]


# ------------------------------------------------------------------ WARC / WACZ

def test_wacz_holds_readable_warc_records_at_the_indexed_places(visited, client, db):
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    arc = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(io.BytesIO(data)).read("archive.wacz")))
    package = json.loads(arc.read("datapackage.json"))
    assert package["wacz_version"] == "1.1.1"
    warc = arc.read("archive/data.warc.gz")
    seen = {}
    for line in arc.read("indexes/index.cdxj").decode().splitlines():
        meta = json.loads(line.split(" ", 2)[2])
        part = warc[int(meta["offset"]):int(meta["offset"]) + int(meta["length"])]
        head, _, rest = gzip.decompress(part).partition(b"\r\n\r\n")
        assert head.startswith(b"WARC/1.1\r\nWARC-Type: resource\r\n")
        fields = dict(h.split(b": ", 1) for h in head.split(b"\r\n")[1:])
        body = rest[:int(fields[b"Content-Length"])]
        assert rest[len(body):] == b"\r\n\r\n"
        assert fields[b"WARC-Block-Digest"].decode() == "sha256:" + hashlib.sha256(body).hexdigest() == meta["digest"]
        seen[meta["url"]] = body
    assert seen[URL + "?r=1"] == b"<html>Pay to SYNTHETIC</html>"
    assert seen["urn:view:" + URL + "?r=1"] == PNG
    assert gzip.decompress(warc).count(b"WARC/1.1\r\n") == 4     # warcinfo + 3 resources
    page = json.loads(arc.read("pages/pages.jsonl").decode().splitlines()[1])
    assert page["url"] == URL + "?r=1" and page["title"] == "SYNTHETIC quick profit"


def test_a_hostile_address_cannot_add_warc_headers(monkeypatch):
    at = datetime(2026, 12, 15, tzinfo=timezone.utc)
    bad = "https://x.test/a\r\nWARC-Type: response\r\n\r\nfake \u0ba4"
    raw = wacz.build(bad, "t", at, [(bad, "text/html", b"x")], "s", "seed")
    warc = gzip.decompress(zipfile.ZipFile(io.BytesIO(raw)).read("archive/data.warc.gz"))
    assert b"\r\nWARC-Type: response" not in warc and b"a%0D%0AWARC-Type:%20response" in warc
    monkeypatch.setattr("time.time", lambda: 1.9e9)  # another day: the archive must still be the same
    assert raw == wacz.build(bad, "t", at, [(bad, "text/html", b"x")], "s", "seed")     # byte-identical


# ------------------------------------------------------------------ the seal

def test_the_manifest_hash_is_in_the_audit_chain(visited, client, db):
    got = make(client, record_id(db))
    sealed = events(db, "evidence.sealed")
    assert len(sealed) == 1 and sealed[0][3]["manifest_sha256"] == got["bundle"]["manifest_sha256"]
    z = zipfile.ZipFile(io.BytesIO(zipped(client, got["bundle"]["id"])))
    assert hashlib.sha256(z.read("manifest.json")).hexdigest() == got["bundle"]["manifest_sha256"]
    ev = json.loads(z.read("seal.json"))["event"]
    stored = q(db, "SELECT encode(event_hash, 'hex') FROM audit.event WHERE seq = %s", got["bundle"]["audit_seq"])[0][0]
    assert bundlecheck.event_hash(ev) == ev["event_hash"] == stored


def test_sql_a_bundle_without_its_audit_entry_is_refused(visited, client, db, settings):
    got = make(client, record_id(db))["bundle"]
    uid = q(db, "SELECT created_by FROM app.evidence_bundle")[0][0]
    for new_id, seq, man, msg in ((999, got["audit_seq"], got["manifest_sha256"], "sealed"),
                                  (got["id"], 1, got["manifest_sha256"], "sealed")):
        with scratch_db.connect("thadam_app", db, autocommit=False) as c:
            c.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
            with pytest.raises(psycopg.errors.RaiseException, match=msg):
                c.execute("INSERT INTO app.evidence_bundle (id, record_id, manifest_sha256, created_by, audit_seq) "
                          "VALUES (%s, %s, %s, %s, %s)", (new_id, got["record_id"], bytes.fromhex(man), uid, seq))


@pytest.mark.parametrize("table", ["app.evidence_bundle", "app.bundle_file"])
def test_bundle_rows_are_insert_only(visited, client, db, table):
    make(client, record_id(db))
    col = "created_at" if table.endswith("bundle") else "role"
    with scratch_db.connect("thadam_owner", db) as c:
        for sql in (f"UPDATE {table} SET {col} = {col}", f"DELETE FROM {table}"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(sql)


# ------------------------------------------------------------------ verify: fresh, changed, rebuilt

def verify_file(client, data):
    r = client.post(f"{API}/evidence-bundles/verify-file", content=data)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_fresh_bundle_is_valid_everywhere(visited, client, db, tmp_path):
    got = make(client, record_id(db))
    bid = got["bundle"]["id"]
    stored = client.post(f"{API}/evidence-bundles/{bid}/verify").json()
    assert stored["valid"] is True and stored["problems"] == []
    assert stored["files_checked"] == len(got["manifest"]["files"])
    data = zipped(client, bid)
    assert data == zipped(client, bid)                                  # rebuilt byte-identical
    sent = verify_file(client, data)
    assert sent["valid"] is True and sent["bundle_id"] == bid
    path = tmp_path / "b.zip"
    path.write_bytes(data)
    alone = subprocess.run([sys.executable, "-I", "-S", Path(bundlecheck.__file__), str(path)],
                           capture_output=True, text=True)              # no THADAM code, no packages
    assert alone.returncode == 0 and "RESULT: VALID" in alone.stdout
    assert [e[3]["valid"] for e in events(db, "evidence.verified")] == [True, True]


def test_one_changed_byte_in_any_file_fails_and_names_it(visited, client, db):
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert len(names) > 10
    for name in names:
        size = len(zipfile.ZipFile(io.BytesIO(data)).read(name))
        for at in sorted({0, size // 3, size // 2, size - 1}):
            r = bundlecheck.check_zip(io.BytesIO(rezip(data, (name, flip(at)))))
            assert r["valid"] is False, (name, at)
            assert name in [p["file"] for p in r["problems"]], (name, at, r["problems"])
    r = verify_file(client, rezip(data, ("files/screenshot.png", flip(40))))
    assert r["valid"] is False and r["problems"][0]["file"] == "files/screenshot.png"


def test_a_byte_changed_inside_the_zip_itself_is_found(visited, client, db):
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    at = data.index(PNG) + 100
    r = bundlecheck.check_zip(io.BytesIO(flip(at)(data)))
    assert r["valid"] is False and "files/screenshot.png" in [p["file"] for p in r["problems"]]
    for junk in (b"", b"not a zip", data[:len(data) // 2]):
        assert bundlecheck.check_zip(io.BytesIO(junk))["valid"] is False


def test_missing_and_extra_files_are_named(visited, client, db):
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    r = bundlecheck.check_zip(io.BytesIO(rezip(data, drop=("files/page_text.txt",), extra=[("extra.txt", b"x")])))
    assert {p["file"] for p in r["problems"]} == {"files/page_text.txt", "extra.txt"}


def test_a_changed_stored_file_fails_and_is_named(visited, client, settings, db):
    got = make(client, record_id(db))
    bid = got["bundle"]["id"]
    sha = next(f["sha256"] for f in got["manifest"]["files"] if f["path"] == "files/screenshot.png")
    path = store(settings).path(sha)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    Path(path).write_bytes(flip(30)(Path(path).read_bytes()))
    r = client.post(f"{API}/evidence-bundles/{bid}/verify").json()
    assert r["valid"] is False and [p["file"] for p in r["problems"]] == ["files/screenshot.png"]
    assert client.get(f"{API}/evidence-bundles/{bid}/download").status_code == 500     # never sent as if fine
    os.remove(path)
    r = client.post(f"{API}/evidence-bundles/{bid}/verify").json()
    assert "missing" in r["problems"][0]["problem"]
    assert client.post(f"{API}/records/{got['bundle']['record_id']}/evidence-bundles").status_code == 500


def test_a_rebuilt_bundle_with_new_hashes_is_not_accepted(visited, client, db):
    """Someone edits the text and recalculates every hash: only THADAM's audit log can tell."""
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    z = zipfile.ZipFile(io.BytesIO(data))
    m, seal = json.loads(z.read("manifest.json")), json.loads(z.read("seal.json"))
    files = {f["path"]: z.read(f["path"]) for f in m["files"]}
    files["files/page_text.txt"] = b"nothing to see"
    for f in m["files"]:
        f["sha256"], f["size"] = hashlib.sha256(files[f["path"]]).hexdigest(), len(files[f["path"]])
    raw = bundlecheck.canonical(m)
    sha = hashlib.sha256(raw).hexdigest()
    seal["manifest_sha256"] = sha
    payload = json.loads(seal["event"]["payload_text"]) | {"manifest_sha256": sha}
    seal["event"]["payload_text"] = json.dumps(payload)
    seal["event"]["event_hash"] = bundlecheck.event_hash(seal["event"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for n, b in files.items():
            out.writestr(n, b)
        out.writestr("manifest.json", raw)
        out.writestr("sha256sums.txt", bundlecheck.sums_text(m["files"], sha))
        out.writestr("seal.json", bundlecheck.canonical(seal))
    assert bundlecheck.check_zip(io.BytesIO(buf.getvalue()))["valid"] is True      # the honest limit of a file alone
    r = verify_file(client, buf.getvalue())
    assert r["valid"] is False and "not in THADAM's audit log" in r["problems"][0]["problem"]


def test_a_seal_with_the_same_words_but_other_bytes_is_named(visited, client, db):
    data = zipped(client, make(client, record_id(db))["bundle"]["id"])
    pretty = lambda b: json.dumps(json.loads(b), indent=2).encode()  # noqa: E731
    r = bundlecheck.check_zip(io.BytesIO(rezip(data, ("seal.json", pretty))))
    assert r["valid"] is False and [p["file"] for p in r["problems"]] == ["seal.json"]


def test_a_broken_audit_chain_fails_verification(visited, client, db):
    bid = make(client, record_id(db))["bundle"]["id"]
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("ALTER TABLE audit.event DISABLE TRIGGER USER")
        c.execute("UPDATE audit.event SET action = 'changed' WHERE seq = 2")
        c.execute("ALTER TABLE audit.event ENABLE TRIGGER USER")
        c.commit()
    r = client.post(f"{API}/evidence-bundles/{bid}/verify").json()
    assert r["valid"] is False and r["problems"][0]["file"] == "(audit log)"


# ------------------------------------------------------------------ who may do what

@pytest.mark.parametrize("role,make_code,read_code", [("analyst", 201, 200), ("reviewer", 201, 200),
                                                      ("auditor", 403, 200), ("admin", 403, 403)])
def test_roles(visited, client, settings, clock, db, role, make_code, read_code):
    rid = record_id(db)
    bid = make(client, rid)["bundle"]["id"]
    clock.advance(30)
    login(client, make_user(settings, role), clock)
    assert client.post(f"{API}/records/{rid}/evidence-bundles").status_code == make_code
    assert client.get(f"{API}/records/{rid}/evidence-bundles").status_code == read_code
    assert client.get(f"{API}/evidence-bundles/{bid}").status_code == read_code
    assert client.get(f"{API}/evidence-bundles/{bid}/download").status_code == read_code
    assert client.post(f"{API}/evidence-bundles/{bid}/verify").status_code == read_code
    assert client.post(f"{API}/evidence-bundles/verify-file", content=b"x").status_code == read_code
    assert client.get(f"{API}/evidence-bundles/{bid}/certificate.docx").status_code == read_code
    assert client.get(f"{API}/evidence-bundles").status_code == read_code


def test_every_bundle_in_one_list_newest_first(visited, client, db):
    """Stage 6 (B13): all sealed bundles across cases, with the case they belong to; search and pages."""
    rid = record_id(db)
    other = q(db, "SELECT id FROM app.record WHERE id <> %s ORDER BY id LIMIT 1", rid)[0][0]
    first, second, third = make(client, rid), make(client, other), make(client, rid)
    r = client.get(f"{API}/evidence-bundles")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    got = r.json()
    assert got["total"] == 3 and [b["id"] for b in got["bundles"]] == \
        [third["bundle"]["id"], second["bundle"]["id"], first["bundle"]["id"]]
    top = got["bundles"][0]
    ack, site = q(db, "SELECT c.ncrp_ack_no, i.value_norm FROM app.record r JOIN app.complaint c ON c.id = r.complaint_id "
                      "JOIN app.indicator i ON i.id = r.indicator_id WHERE r.id = %s", rid)[0]
    assert top == {"id": third["bundle"]["id"], "record_id": rid, "ncrp_ack_no": ack, "website": site,
                   "manifest_sha256": third["bundle"]["manifest_sha256"], "has_wacz": third["bundle"]["has_wacz"],
                   "created_by": third["bundle"]["created_by"], "created_at": top["created_at"], "synthetic": True,
                   "notice": None}
    assert [b["id"] for b in client.get(f"{API}/evidence-bundles", params={"find": "quickprofit-trade"}).json()["bundles"]] \
        == [third["bundle"]["id"], first["bundle"]["id"]]
    assert client.get(f"{API}/evidence-bundles", params={"find": "%"}).json()["total"] == 0     # taken as written
    page = client.get(f"{API}/evidence-bundles", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 3 and [b["id"] for b in page["bundles"]] == [first["bundle"]["id"]]
    for bad in ({"limit": 0}, {"limit": 201}, {"offset": -1}, {"find": "x" * 201}):
        assert client.get(f"{API}/evidence-bundles", params=bad).status_code == 422


def test_unknown_ids_and_empty_uploads(visited, client):
    for m, p in (("post", "/records/999999/evidence-bundles"), ("get", "/records/999999/evidence-bundles"),
                 ("get", "/evidence-bundles/999999"), ("get", "/evidence-bundles/999999/download"),
                 ("post", "/evidence-bundles/999999/verify")):
        assert getattr(client, m)(API + p).status_code == 404, p
    assert client.post(f"{API}/evidence-bundles/verify-file", content=b"").status_code == 422


def test_item_names_match_the_code():
    assert list(evidence.PS_ITEMS) == PS_N
