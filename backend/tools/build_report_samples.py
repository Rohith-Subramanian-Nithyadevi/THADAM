"""Makes the three SYNTHETIC sample reports in docs/samples (F30): English full case, Tamil full case, and a complaint with no website.

Dev tool. Runs in the tests container (it needs LibreOffice and a throwaway database), writes to the folder given:
  python -m tools.build_report_samples /out
"""

import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import reportdoc, reportmodel
from tests.reporthelp import load, model_of, rev_of, store, world
from tests.test_intake import row


def main(out: Path, only: str = "") -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, world(Path(tmp)) as w:
        load(w.client, w.settings, [row(Acknowledgement_No="SYNTHETIC-2026122000889", Suspect_Website_URL="", Suspect_Mobile_No="",
                                        Suspect_Email="", Suspect_UPI_ID="",
                                        Crime_Additional_Information="A man phoned me and took my money. I do not know any website.")], "SYNTHETIC-min.csv")
        for n, (name, rev, lang) in enumerate((("english-full", w.rev, "en"), ("tamil-full", w.rev, "ta"),
                                               ("no-website", rev_of(w.db, "SYNTHETIC-2026122000889"), "en")), 1):
            if only and only not in name:
                continue
            t = time.perf_counter()
            now = datetime.now(timezone.utc) + timedelta(minutes=32)   # after the sample's second watch check, which runs 31 minutes ahead
            model = model_of(w.settings, rev, now=now, language=lang)
            t1 = time.perf_counter()
            info = {"ref_no": f"THADAM-RPT-2026-{n:06d}", "generated_at": now.isoformat(), "fingerprint": reportmodel.fingerprint(model)}
            docx = reportdoc.build_docx(model, lang, info, lambda sha: b"".join(store(w.settings).read_verified(sha)), reportdoc.logo())
            t2 = time.perf_counter()
            pdf = reportdoc.to_pdf(docx)
            t3 = time.perf_counter()
            (out / f"SYNTHETIC-report-{name}.pdf").write_bytes(pdf)
            print(f"{name}: {reportdoc.page_count(pdf)} pages, {len(pdf) / 1024:.0f} KB, data {t1 - t:.1f} s, layout {t2 - t1:.1f} s, PDF {t3 - t2:.1f} s")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "")
