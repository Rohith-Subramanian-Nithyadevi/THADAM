"""F30: builds SYNTHETIC complaints with everything THADAM can hold, for the report tests and the sample PDFs.

Nothing here talks to a network: visits, lookups, blacklists and the model are the scripted fakes other tests use.
"""

import hashlib
import io
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from app import (campaign, capture, classifyflow, contentflow, correlate, enrich, extract, intake, intel, llm, monitor, notice, payflow,
                 payments, reading, report, roles, score)
from app.blobstore import BlobStore
from tests.authhelp import API, login, make_user
from tests.fake_llm import FakeRuntime
from tests.test_capture_flow import FakeBus, fake_visit, run_tick
from tests.test_enrich_flow import FakeLookups
from tests.test_intake import csv_bytes, q, row, upload

ACK = "SYNTHETIC-2026122000001"
SITE = "https://quickprofit-trade.test/join"
UPI = "quickprofit.desk@labupi"
OLD_UPI = "other.desk@labupi"
STORY = (f"On 30 November I was added to a WhatsApp group. They sent {SITE} and said my money would double. I paid Rs 1,25,000 to "
         f"{UPI} after a call from +91 90000 10101. Later refund-helpdesk.test asked for a refund fee. The real bank is "
         "labbank-official.test. Call me on +91 80000 10101. - Kavitha Ramesh")
STORY_TA = (f"வாட்ஸ்அப் குழுவில் சேர்த்தார்கள். {SITE} என்ற இணையதளத்தை அனுப்பி பணம் இரட்டிப்பாகும் என்றார்கள். "
            f"நான் ரூ 1,25,000 தொகையை {UPI} கணக்குக்கு அனுப்பினேன். பிறகு refund-helpdesk.test கட்டணம் கேட்டது.")
PAGE = (f"Quick Profit trading. Guaranteed 30% weekly returns with zero risk for every member of our group. Only 12 seats left today.\n"
        f"Pay by UPI to {UPI}\nAccount name: Ravi Kumar (SYNTHETIC)\nPay now https://go.hoplink-lab.test/p\n")
FEED = (b"value,category,listed_at\r\nquickprofit-trade.test,investment scam,2026-12-01T10:00:00Z\r\n")
SUSPECT = dict(Suspect_Name="Agent Priya", Suspect_Mobile="9000010101", Suspect_Email="desk@quickprofit-trade.test",
               Suspect_Website_URL=SITE, Suspect_UPI_ID=UPI, Suspect_Bank_Account="", Suspect_IFSC="")


def screenshot(upi: str = UPI) -> bytes:
    """A real picture of a made-up payment page, with a QR code that can be read."""
    import zxingcpp
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1920, 1300), "#f3f6fb")
    d = ImageDraw.Draw(img)
    big = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 64)
    mid = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 38)
    d.rectangle((0, 0, 1920, 150), fill="#1d3f72")
    d.text((80, 34), "Quick Profit Trading (SYNTHETIC)", font=big, fill="white")
    for i, line in enumerate(("Guaranteed 30% weekly returns", "Only 12 seats left today", f"Pay by UPI to {upi}",
                              "Account name: Ravi Kumar (SYNTHETIC)")):
        d.text((80, 260 + 80 * i), line, font=mid, fill="#1b2430")
    code = zxingcpp.create_barcode(f"upi://pay?pa={upi}&pn=Ravi%20Kumar&am=125000&cu=INR&tn=SYNTHETIC", zxingcpp.BarcodeFormat.QRCode)
    qr = Image.fromarray(zxingcpp.write_barcode_to_image(code, scale=12)).convert("RGB")
    img.paste(qr, (1250, 260))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def store(settings) -> BlobStore:
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def load(client, settings, rows, name) -> int:
    r = upload(client, csv_bytes(rows), name=name)
    assert r.status_code == 201, r.text
    b = r.json()["batch"]["id"]
    assert intake.process_batch(settings, b, "w1") == "done"
    assert extract.process_batch(settings, b, "w1") == "done"
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def visit_all(settings, picture: bytes | None = None, fail: tuple = (), text: str = PAGE) -> None:
    """Answer every waiting visit. Hosts in `fail` time out."""
    picture = picture or screenshot()

    def real_picture(out, meta):
        (out / "screenshot.png").write_bytes(picture)
        meta["screenshot"] = {"name": "screenshot.png", "sha256": hashlib.sha256(picture).hexdigest(), "size": len(picture)}

    bus = FakeBus()
    for _ in range(8):
        run_tick(settings, bus)
        for job in bus.jobs:
            host = job["url"].split("/")[2]
            if host in fail:
                fake_visit(settings, bus, job, result={
                    "schema": capture.RESULT_SCHEMA, "token": job["token"], "db": job["db"], "input_url": job["url"], "final_url": None,
                    "started_at": "2026-12-13T10:00:00Z", "finished_at": "2026-12-13T10:00:30Z", "nav_error": "net::ERR_TIMED_OUT",
                    "http_status": None, "title": None, "hops": [], "blocked": [], "third_party_hosts": [], "elements": {}, "tls": None,
                    "proxy_log": [], "files": {}, "persona": job["persona"]["name"], "user_agent": "SYNTHETIC-UA", "tool_versions": {"capture": "fake"}})
            else:
                fake_visit(settings, bus, job, title="Quick Profit (SYNTHETIC)", text=text, final=job["url"] + "?ref=1",
                           tamper=real_picture, hops=[{"url": job["url"], "status": 302, "location": job["url"] + "?ref=1"},
                                                      {"url": job["url"] + "?ref=1", "status": 200, "location": None}],
                           blocked=[{"method": "POST", "url": job["url"] + "/track", "reason": "read_only"}])
        bus.jobs.clear()
    run_tick(settings, bus)


def drain(settings) -> None:
    while payflow.tick(settings, analyse=lambda **kw: payments.analyse(**kw, ocr=lambda d: []), versions=lambda: {"analyser": "test"})["done"]:
        pass
    while contentflow.tick(settings)["done"]:
        pass
    while score.tick(settings, store(settings)).get("done"):
        pass


def rev_of(db, ack=ACK) -> int:
    return q(db, "SELECT max(cr.id) FROM app.complaint_revision cr JOIN app.complaint c ON c.id = cr.complaint_id "
                 "WHERE c.ncrp_ack_no = %s", ack)[0][0]


def record_of(db, rev, value=SITE) -> int:
    return q(db, "SELECT r.id FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id JOIN app.complaint_revision cr "
                 "ON cr.complaint_id = r.complaint_id WHERE cr.id = %s AND i.value_norm = %s", rev, value)[0][0]


def suggestion(web="fake_investment_trading"):
    return json.dumps({"reasons": [{"source": "page", "words": "Guaranteed 30% weekly returns"}],
                       "website_type": [{"code": web, "percent": 84}, {"code": "phishing", "percent": 9}],
                       "fraud_type": [{"code": "upi", "percent": 70}]})


def full_case(client, settings, clock, db, *, story=STORY, ack=ACK) -> dict:
    """One complaint in two versions with visits, lookups, score, AI, decisions, evidence, a notice and a watch."""
    analyst, reviewer = make_user(settings, "analyst"), make_user(settings, "reviewer")

    def as_(user):
        clock.advance(30)
        login(client, user, clock)

    as_(analyst)
    base = row(Acknowledgement_No=ack, Crime_Additional_Information=story, Fraud_Amount="125000.00", **SUSPECT)
    others = [row(Acknowledgement_No=f"SYNTHETIC-202612200100{i}", Crime_Additional_Information=t, **{k: "" for k in SUSPECT},
                  Fraud_Amount="40000.00") for i, t in enumerate((
                      f"I paid to {UPI} on http://instaloan-cash.test/apply.", f"The site {SITE} took money through {UPI}."))]
    load(client, settings, [base, *others], "SYNTHETIC-one.csv")
    load(client, settings, [{**base, "Current_NCRP_Status": "Under investigation"}], "SYNTHETIC-two.csv")
    rev = rev_of(db, ack)
    enrich.tick(settings, store(settings), lambda job: FakeLookups())
    intel.tick(settings, store(settings), lambda s, url, n: ("ok", None, FEED))
    visit_all(settings, fail=("refund-helpdesk.test",))
    enrich.tick(settings, store(settings), lambda job: FakeLookups())
    drain(settings)
    campaign.tick(settings)
    intel.tick(settings, store(settings), lambda s, url, n: ("ok", None, FEED))
    drain(settings)
    assert client.post(f"{API}/revisions/{rev}/reading").status_code in (200, 201, 202)
    with FakeRuntime() as fake:
        llm_client = llm.LlmClient(fake.base_url, fake.model, timeout=5)
        fake.default = suggestion()
        while classifyflow.tick(settings, llm_client)["done"]:
            pass
        fake.default = json.dumps({"points": [{"kind": "payment", "words": story[:20]}], "summary": "The victim was sent a link and paid.",
                                   "fraud_type": [{"code": "upi", "percent": 70}]})
        reading.tick(settings, llm_client)
    rid = record_of(db, rev)
    r = client.post(f"{API}/records/{rid}/decisions", json={"action": "accept", "remarks": "SYNTHETIC remark: matches the page."})
    assert r.status_code == 201, r.text
    flag = q(db, "SELECT f.id FROM app.flag_result f WHERE f.result AND f.score_run_id = (SELECT max(s.id) FROM app.score_run s "
                 "JOIN app.record r ON r.indicator_id = s.indicator_id WHERE r.id = %s) ORDER BY f.id LIMIT 1", rid)[0][0]
    r = client.post(f"{API}/flags/{flag}/confirmation", json={"state": "confirmed", "remark": "SYNTHETIC flag check"})
    assert r.status_code == 201, r.text
    as_(reviewer)
    assert client.post(f"{API}/records/{rid}/approval", json={"decision": "approved", "remark": "SYNTHETIC approval"}).status_code == 201
    as_(analyst)
    bundle = client.post(f"{API}/records/{rid}/evidence-bundles")
    assert bundle.status_code == 201, bundle.text
    n = client.post(f"{API}/notices", json={
        "officer_name": "SYNTHETIC Officer", "officer_rank": "SYNTHETIC Rank", "authorisation_order_no": "SYN/79/2026",
        "authorisation_order_date": "2026-12-01", "addressee_name": "Lab Registrar One (SYNTHETIC)",
        "addressee_email": "abuse@lab-registrar-one.test", "provisions": "SYNTHETIC provision text typed by the officer",
        "record_ids": [rid]})
    assert n.status_code == 201, n.text
    notice.tick(settings, convert=lambda docx: b"%PDF-1.4 SYNTHETIC", versions=lambda: {"fake": "1"})
    site = q(db, "SELECT u.domain_id, i.id FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id LEFT JOIN app.url u ON "
                 "u.indicator_id = i.id WHERE r.id = %s", rid)[0]
    w = client.post(f"{API}/monitor/targets", json={"website_id": site[0], "tier": "daily"})
    assert w.status_code == 201, w.text
    # first check of the watch: the page names another UPI ID; the next check sees it changed back
    visit_all(settings, fail=("refund-helpdesk.test",), text=PAGE.replace(UPI, OLD_UPI), picture=screenshot(OLD_UPI))
    drain(settings)
    monitor.tick(settings, datetime.now(timezone.utc) + timedelta(minutes=31))
    assert client.post(f"{API}/monitor/targets/{w.json()['id']}/check").status_code == 202
    visit_all(settings, fail=("refund-helpdesk.test",))
    drain(settings)
    monitor.tick(settings, datetime.now(timezone.utc) + timedelta(minutes=31))
    return {"rev": rev, "rid": rid, "analyst": analyst, "reviewer": reviewer, "as": as_, "flag": flag, "bundle": bundle.json(),
            "domain": site[0], "indicator": site[1]}


# ------------------------------------------------------------------ reading a report model

ALL = {"language": "en", "include_narrative": True, "include_screenshots": True, "full_links": False}


def model_of(settings, rev, *, officer=True, now=None, **options):
    from app import reportmodel

    with score.connect(settings, "test") as conn:
        return reportmodel.build_report_model(conn, settings, rev, {**ALL, **options}, officer=officer, now=now)


def section(model, sid):
    return next(s for s in model["sections"] if s["id"] == sid)


def text_of(part, lang="en") -> str:
    """Every word of a section, a block or the whole model, one line per value."""
    from app.reporttext import words

    out = []

    def walk(x):
        if isinstance(x, (str, int)) or (isinstance(x, dict) and ("t" in x and "k" not in x or "en" in x or "v" in x)):
            out.append("\n".join(words(v, lang) for v in x["v"]) if isinstance(x, dict) and isinstance(x.get("v"), list) else words(str(x) if isinstance(x, int) else x, lang))
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, dict):
            for key in ("title", "text", "head", "rows", "caption", "blocks", "front", "sections"):
                if key in x:
                    walk(x[key])

    walk(part)
    return "\n".join(out)


# ------------------------------------------------------------------ one finished case for many read-only tests

class World:
    """A scratch database, an API client and one full SYNTHETIC case. Building it takes seconds, so tests that only read share it."""

    def __init__(self, db, settings, client, clock, case):
        self.db, self.settings, self.client, self.clock, self.case = db, settings, client, clock, case
        self.rev, self.rid = case["rev"], case["rid"]

    def model(self, **options):
        return model_of(self.settings, options.pop("rev", self.rev), **options)

    def q(self, sql, *args):
        return q(self.db, sql, *args)


@contextmanager
def world(tmp, build=full_case, **kw):
    import time
    import uuid

    import pytest
    from fastapi.testclient import TestClient

    from app import auth, capture
    from app.config import Settings, get_settings
    from app.main import create_app
    from tools import scratch_db

    class Clock:
        t = time.time()

        def __call__(self):
            return self.t

        def advance(self, seconds):
            self.t += seconds

    name, clock = f"thadam_test_{uuid.uuid4().hex[:8]}", Clock()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(auth, "clock", clock)
        for module in (intake, extract, roles, correlate, capture, enrich, score, intel, payflow, notice, reading, report):
            mp.setattr(module, "dispatch", lambda *a, **k: None)
        scratch_db.create(name)
        try:
            scratch_db.upgrade(name)
            settings = Settings(postgres_db=name, network_mode="lab", blob_root=str(tmp / "blobs"), capture_outbox=str(tmp / "outbox"),
                                capture_host_gap_seconds=0)
            app = create_app(None)
            app.dependency_overrides[get_settings] = lambda: settings
            with TestClient(app, headers={"X-Requested-With": "thadam"}) as client:
                yield World(name, settings, client, clock, build(client, settings, clock, name, **kw))
        finally:
            scratch_db.drop(name)
