"""F25: the DRAFT Section 63(4)(c) certificate. Part A from the sealed bundle, Part B blank, DRAFT on every page.
All data SYNTHETIC."""

import io
import json
import zipfile

from docx import Document

from app import certificate
from tests.authhelp import API
from tests.test_capture_flow import queued, settings, store  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import make, record_id, visited, zipped  # noqa: F401
from tests.test_intake import q


def draft(client, bid):
    r = client.get(f"{API}/evidence-bundles/{bid}/certificate.docx")
    assert r.status_code == 200, r.text
    assert "DRAFT" in r.headers["content-disposition"]
    return r.content


def text_of(body):
    doc = Document(io.BytesIO(body))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    return doc, "\n".join([p.text for p in doc.paragraphs] + cells)


def test_part_a_lists_every_file_and_hash_of_the_bundle(visited, client, db):
    bid = make(client, record_id(db))["bundle"]["id"]
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(zipped(client, bid))).read("manifest.json"))
    doc, text = text_of(draft(client, bid))
    for f in manifest["files"]:
        assert f["path"] in text and f["sha256"] in text
    sealed = q(db, "SELECT encode(manifest_sha256, 'hex') FROM app.evidence_bundle WHERE id = %s", bid)[0][0]
    assert sealed in text
    assert "SYNTHETIC" in text and "must not be produced as evidence" in text


def test_part_b_is_blank_and_draft_is_on_every_page(visited, client, db):
    bid = make(client, record_id(db))["bundle"]["id"]
    doc, text = text_of(draft(client, bid))
    paras = [p.text for p in doc.paragraphs]
    after_b = paras[paras.index("Part B (to be completed by the expert)") + 2:]
    assert len(after_b) == 8 and all(set(line) == {"_"} for line in after_b)
    for sec in doc.sections:
        assert certificate.WATERMARK in sec.header.paragraphs[0].text
        assert certificate.PLACEHOLDER in sec.footer.paragraphs[0].text
    assert "Signature: ____" in text                  # nobody's name or signature is filled in


def test_every_draft_is_audited_with_its_hash(visited, client, db):
    bid = make(client, record_id(db))["bundle"]["id"]
    body = draft(client, bid)
    row = q(db, "SELECT payload FROM audit.event WHERE action = 'certificate.drafted'")
    assert len(row) == 1 and row[0][0]["sha256"] == certificate.digest(body) and row[0][0]["draft"] is True


def test_a_damaged_stored_file_gives_no_draft(visited, client, settings, db):
    import os
    bid = make(client, record_id(db))["bundle"]["id"]
    sha = q(db, "SELECT encode(manifest_sha256, 'hex') FROM app.evidence_bundle WHERE id = %s", bid)[0][0]
    path = store(settings).path(sha)
    os.chmod(path, 0o644)
    with open(path, "r+b") as f:
        f.write(b"X")
    assert client.get(f"{API}/evidence-bundles/{bid}/certificate.docx").status_code == 409


def test_unknown_bundle(client, analyst):  # noqa: F811
    assert client.get(f"{API}/evidence-bundles/999/certificate.docx").status_code == 404
