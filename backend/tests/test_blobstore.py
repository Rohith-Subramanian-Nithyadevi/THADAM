"""F04: content-addressed file store.

Acceptance (FEATURES F04): storing the same bytes twice keeps one file; a changed byte is detected on read;
every read is logged. Design: DATABASE_DESIGN §4.4 (app.artifact_blob) and §9 (files on disk).
Every test uses its own scratch database and its own temporary blob folder, never the real volume.
"""

import hashlib
import io
import os
import stat
import threading
import zipfile

import psycopg
import pytest

from app import blobstore
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore, BlobTooLarge
from tests.authhelp import API, events, login, make_user
from tools import scratch_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64
HTML = b"<!DOCTYPE html><html><body>SYNTHETIC page</body></html>"


@pytest.fixture()
def settings(db, tmp_path):
    """Override of the shared fixture: same scratch database, plus a throwaway blob folder."""
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), blob_max_bytes=4 * 1024 * 1024)


@pytest.fixture()
def store(settings):
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def _path(store, sha_hex):
    return os.path.join(store.root, "sha256", sha_hex[:2], sha_hex[2:4], sha_hex)


def _rows(db):
    with scratch_db.connect("thadam_owner", db) as c:
        return c.execute("SELECT encode(sha256,'hex'), size_bytes, mime, storage_path, created_by_component "
                         "FROM app.artifact_blob ORDER BY 1").fetchall()


def _all_files(store):
    out = []
    for dirpath, _dirs, files in os.walk(store.root):
        out += [os.path.join(dirpath, f) for f in files]
    return out


def _corrupt(path):
    os.chmod(path, 0o644)
    with open(path, "r+b") as f:
        first = f.read(1)
        f.seek(0)
        f.write(bytes([first[0] ^ 0x01]))


# ------------------------------------------------------------------ writing

def test_same_bytes_twice_keep_one_file_and_one_row(store, app_conn, db):
    first = store.put(app_conn, b"SYNTHETIC evidence", component="test")
    app_conn.commit()
    second = store.put(app_conn, io.BytesIO(b"SYNTHETIC evidence"), component="test")
    app_conn.commit()
    sha = hashlib.sha256(b"SYNTHETIC evidence").hexdigest()
    assert first.sha256 == second.sha256 == sha
    assert first.created is True and second.created is False
    assert _all_files(store) == [_path(store, sha)]
    assert _rows(db) == [(sha, 18, "text/plain", f"sha256/{sha[:2]}/{sha[2:4]}/{sha}", "test")]


def test_stored_file_is_read_only_and_no_temp_file_is_left(store, app_conn):
    ref = store.put(app_conn, PNG, component="test")
    mode = stat.S_IMODE(os.stat(_path(store, ref.sha256)).st_mode)
    assert mode == 0o444
    assert len(_all_files(store)) == 1  # the temp file is gone


def test_large_stream_is_hashed_correctly(store, app_conn):
    data = os.urandom(3 * 1024 * 1024 + 17)  # more than one read chunk
    ref = store.put(app_conn, io.BytesIO(data), component="test")
    assert ref.sha256 == hashlib.sha256(data).hexdigest()
    assert ref.size == len(data)
    with open(_path(store, ref.sha256), "rb") as f:
        assert f.read() == data


def test_too_large_is_refused_and_leaves_nothing(store, app_conn, db):
    with pytest.raises(BlobTooLarge):
        store.put(app_conn, io.BytesIO(b"x" * (store.max_bytes + 1)), component="test")
    assert _all_files(store) == []
    assert _rows(db) == []


def test_exactly_the_limit_is_accepted(store, app_conn):
    ref = store.put(app_conn, b"y" * store.max_bytes, component="test")
    assert ref.size == store.max_bytes


def _xlsx() -> bytes:
    from openpyxl import Workbook

    buf = io.BytesIO()
    Workbook().save(buf)
    return buf.getvalue()


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "SYNTHETIC")
    return buf.getvalue()


@pytest.mark.parametrize("data,mime", [
    (PNG, "image/png"),
    (JPEG, "image/jpeg"),
    (b"GIF89a" + b"\x00" * 20, "image/gif"),
    (b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 20, "image/webp"),
    (PDF, "application/pdf"),
    (HTML, "text/html"),
    (b"  <html lang='ta'><p>SYNTHETIC</p></html>", "text/html"),
    ("SYNTHETIC உரை".encode(), "text/plain"),
    (b'{"kind": "SYNTHETIC"}', "application/json"),
    (b"\x1f\x8b\x08\x00" + b"\x00" * 20, "application/gzip"),
    (_zip(), "application/zip"),
    (_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    (b"\x00\x01\x02\xff\xfe" * 10, "application/octet-stream"),
    (b"", "application/octet-stream"),
])
def test_type_is_worked_out_from_the_bytes(store, app_conn, data, mime):
    assert store.put(app_conn, data, component="test").mime == mime


def test_existing_corrupt_file_is_not_reused(store, app_conn):
    ref = store.put(app_conn, b"original SYNTHETIC", component="test")
    app_conn.commit()
    path = _path(store, ref.sha256)
    _corrupt(path)
    before = open(path, "rb").read()
    with pytest.raises(BlobCorrupt):
        store.put(app_conn, b"original SYNTHETIC", component="test")
    assert open(path, "rb").read() == before  # write-once: the bad file is left for investigation


def test_parallel_writes_of_the_same_bytes(store, settings, db):
    errors = []

    def write():
        try:
            with scratch_db.connect("thadam_app", db) as c:
                store.put(c, b"SYNTHETIC same content", component="test")
                c.commit()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=write) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(_all_files(store)) == 1
    assert len(_rows(db)) == 1


@pytest.mark.parametrize("component", ["", "Capture", "x" * 40, "a;b"])
def test_component_name_is_checked(store, app_conn, component):
    with pytest.raises(ValueError):
        store.put(app_conn, b"z", component=component)


# ------------------------------------------------------------------ the database row is write-once

def test_app_role_cannot_change_or_remove_rows(store, app_conn):
    store.put(app_conn, b"row SYNTHETIC", component="test")
    app_conn.commit()
    for sql in ("UPDATE app.artifact_blob SET mime = 'text/html'", "DELETE FROM app.artifact_blob",
                "TRUNCATE app.artifact_blob"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(sql)
        app_conn.rollback()


def test_even_the_owner_cannot_change_or_remove_rows(store, app_conn, owner_conn):
    store.put(app_conn, b"row SYNTHETIC", component="test")
    app_conn.commit()
    # TRUNCATE ... CASCADE: since F09 the capture tables point at artifact_blob, so a plain TRUNCATE is already
    # stopped by the foreign keys (checked below); CASCADE gets past those and must still hit the trigger.
    for sql in ("UPDATE app.artifact_blob SET mime = 'text/html'", "DELETE FROM app.artifact_blob",
                "TRUNCATE app.artifact_blob CASCADE"):
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            owner_conn.execute(sql)
        owner_conn.rollback()
    with pytest.raises((psycopg.errors.FeatureNotSupported, psycopg.errors.RaiseException)):
        owner_conn.execute("TRUNCATE app.artifact_blob")
    owner_conn.rollback()


def test_row_must_match_its_hash(app_conn):
    good = hashlib.sha256(b"a").digest()
    bad_rows = [
        (b"\x00" * 31, 1, "text/plain", "sha256/00/00/" + "00" * 31),
        (good, 1, "text/plain", "sha256/00/00/" + good.hex()),  # path does not match the hash
        (good, -1, "text/plain", f"sha256/{good.hex()[:2]}/{good.hex()[2:4]}/{good.hex()}"),
    ]
    for sha, size, mime, path in bad_rows:
        with pytest.raises(psycopg.errors.CheckViolation):
            app_conn.execute("INSERT INTO app.artifact_blob (sha256, size_bytes, mime, storage_path, "
                             "created_by_component) VALUES (%s, %s, %s, %s, 'test')", (sha, size, mime, path))
        app_conn.rollback()


# ------------------------------------------------------------------ reading in code

def test_read_returns_the_bytes(store, app_conn):
    ref = store.put(app_conn, PDF, component="test")
    assert b"".join(store.read_verified(ref.sha256)) == PDF


def test_a_changed_byte_is_detected(store, app_conn):
    ref = store.put(app_conn, PDF, component="test")
    _corrupt(_path(store, ref.sha256))
    with pytest.raises(BlobCorrupt):
        store.check(ref.sha256)
    with pytest.raises(BlobCorrupt):
        b"".join(store.read_verified(ref.sha256))


def test_missing_file_is_reported(store, app_conn):
    ref = store.put(app_conn, PDF, component="test")
    os.chmod(_path(store, ref.sha256), 0o644)
    os.remove(_path(store, ref.sha256))
    with pytest.raises(BlobMissing):
        store.check(ref.sha256)


@pytest.mark.parametrize("bad", ["../../etc/passwd", "A" * 64, "0" * 63, "g" * 64, ""])
def test_only_lowercase_hex_hashes_are_accepted(store, bad):
    with pytest.raises(ValueError):
        store.check(bad)


# ------------------------------------------------------------------ reading through the API

@pytest.fixture()
def stored(store, settings):
    from app.db import connect

    with connect(settings, "thadam-test") as c:
        refs = {name: store.put(c, data, component="test")
                for name, data in {"png": PNG, "html": HTML, "pdf": PDF}.items()}
        c.commit()
    return refs


@pytest.mark.parametrize("role", ["analyst", "reviewer", "auditor"])
def test_reader_roles_get_the_file_and_the_read_is_logged(client, settings, clock, db, stored, role):
    user = make_user(settings, role)
    login(client, user, clock)
    sha = stored["pdf"].sha256
    r = client.get(f"{API}/blobs/{sha}")
    assert r.status_code == 200
    assert r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == f'attachment; filename="{sha}.pdf"'
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-thadam-sha256"] == sha
    reads = events(db, "blob.")
    assert [(e[0], e[1], e[2], e[3]["result"]) for e in reads] == [("blob.read", "user", sha, "ok")]


def test_images_open_inline_but_pages_never_do(client, settings, clock, stored):
    login(client, make_user(settings, "analyst"), clock)
    r = client.get(f"{API}/blobs/{stored['png'].sha256}")
    assert r.headers["content-disposition"].startswith("inline")
    r = client.get(f"{API}/blobs/{stored['html'].sha256}")
    # A captured page is untrusted: it is downloaded, never shown as a page of THADAM.
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.content == HTML


def test_admin_may_not_read_evidence_files(client, settings, clock, db, stored):
    login(client, make_user(settings, "admin"), clock)
    r = client.get(f"{API}/blobs/{stored['pdf'].sha256}")
    assert r.status_code == 403
    assert [e[0] for e in events(db, "access.")] == ["access.denied"]
    assert events(db, "blob.") == []


def test_signed_out_gets_401(client, stored):
    assert client.get(f"{API}/blobs/{stored['pdf'].sha256}").status_code == 401


def test_unknown_hash_is_404_and_logged(client, settings, clock, db, stored):
    login(client, make_user(settings, "analyst"), clock)
    sha = "ab" * 32
    assert client.get(f"{API}/blobs/{sha}").status_code == 404
    assert [(e[0], e[2], e[3]["result"]) for e in events(db, "blob.")] == [("blob.read", sha, "not_found")]


@pytest.mark.parametrize("bad", ["AB" * 32, "ab" * 31, "zz" * 32, "..%2F..%2Fetc%2Fpasswd"])
def test_malformed_hash_is_refused(client, settings, clock, stored, bad):
    login(client, make_user(settings, "analyst"), clock)
    assert client.get(f"{API}/blobs/{bad}").status_code in (404, 422)


def test_changed_byte_is_refused_before_any_byte_is_sent(client, settings, clock, db, store, stored):
    login(client, make_user(settings, "reviewer"), clock)
    sha = stored["pdf"].sha256
    _corrupt(_path(store, sha))
    r = client.get(f"{API}/blobs/{sha}")
    assert r.status_code == 500
    assert r.json() == {"detail": "blob_integrity_failed"}
    assert PDF[5:] not in r.content
    logged = [(e[0], e[3]["result"]) for e in events(db, "blob.")]
    assert logged == [("blob.read", "integrity_failed")]


def test_missing_file_is_500_and_logged(client, settings, clock, db, store, stored):
    login(client, make_user(settings, "auditor"), clock)
    sha = stored["pdf"].sha256
    os.chmod(_path(store, sha), 0o644)
    os.remove(_path(store, sha))
    r = client.get(f"{API}/blobs/{sha}")
    assert r.status_code == 500 and r.json() == {"detail": "blob_missing"}
    assert [(e[0], e[3]["result"]) for e in events(db, "blob.")] == [("blob.read", "missing")]


def test_change_during_sending_is_caught_and_logged(client, settings, clock, db, store, stored, monkeypatch):
    """If the file changes after the first check, the second hash (while sending) catches it."""
    login(client, make_user(settings, "analyst"), clock)
    sha = stored["pdf"].sha256
    _corrupt(_path(store, sha))
    monkeypatch.setattr(BlobStore, "check", lambda self, sha_hex: None)  # pretend the first check passed
    with pytest.raises(BlobCorrupt):
        client.get(f"{API}/blobs/{sha}")
    logged = [(e[0], e[3]["result"]) for e in events(db, "blob.")]
    assert logged == [("blob.read", "ok"), ("blob.read", "integrity_failed_while_sending")]


# ------------------------------------------------------------------ the check tool

def test_blobcheck_on_a_clean_store(store, settings, app_conn, db):
    store.put(app_conn, PNG, component="test")
    app_conn.commit()
    report = blobstore.check_all(settings, sample_percent=100)
    assert report.problems() == 0
    assert report.checked == 1
    assert [(e[0], e[1]) for e in events(db, "blob.")] == [("blob.check", "system")]


def test_blobcheck_finds_every_kind_of_problem(store, settings, app_conn, db):
    ok = store.put(app_conn, b"fine SYNTHETIC", component="test")
    bad = store.put(app_conn, PDF, component="test")
    gone = store.put(app_conn, PNG, component="test")
    writable = store.put(app_conn, HTML, component="test")
    app_conn.commit()
    _corrupt(_path(store, bad.sha256))
    os.chmod(_path(store, bad.sha256), 0o444)
    os.chmod(_path(store, gone.sha256), 0o644)
    os.remove(_path(store, gone.sha256))
    os.chmod(_path(store, writable.sha256), 0o644)
    orphan = hashlib.sha256(b"orphan").hexdigest()  # a file with no row (crash between file and row)
    os.makedirs(os.path.dirname(_path(store, orphan)), exist_ok=True)
    with open(_path(store, orphan), "wb") as f:
        f.write(b"orphan")
    report = blobstore.check_all(settings, sample_percent=100)
    assert report.corrupt == [bad.sha256]
    assert report.missing == [gone.sha256]
    assert report.writable == [writable.sha256]
    assert report.orphans == [orphan]
    assert report.problems() == 4
    assert ok.sha256 not in report.corrupt + report.missing + report.writable
    payload = events(db, "blob.")[-1][3]
    assert payload["corrupt"] == 1 and payload["missing"] == 1 and payload["orphans"] == 1


def test_blobcheck_sample_reads_only_part_of_the_store(store, settings, app_conn):
    for i in range(40):
        store.put(app_conn, f"SYNTHETIC {i}".encode(), component="test")
    app_conn.commit()
    report = blobstore.check_all(settings, sample_percent=5)
    assert 1 <= report.checked < 40
    assert report.rows == 40
