"""Builds wireframe 02 (Intake: upload and file list, column matching, one file's rows + narrative).

Usage: python -I build02.py <out_dir>   (needs the font packages in ./pkgs, see build.py)
Writes intake-*, mapping-*, batch-* for en and ta.
"""
import importlib.util
import sys
from pathlib import Path


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_wf00 = _load("wf00", "build.py")
_wf01 = _load("wf01", "build01.py")
CSS, OUT, font_css, MEASURE = _wf00.CSS, _wf00.OUT, _wf00.font_css, _wf00.MEASURE
CSS01, T01 = _wf01.CSS01, _wf01.T

CSS02 = """
.up{display:flex;gap:16px;align-items:center;padding:12px 16px}
.up .grow{flex:1;color:var(--ink-2);font-size:13px}
.up .file{border:1px solid #8C7F6A;border-radius:3px;background:#FFFFFF;padding:6px 10px;font-size:13.5px;min-width:340px}
button.sec{font:inherit;font-size:13.5px;background:#FFFFFF;color:var(--navy);border:1px solid var(--navy);border-radius:3px;padding:6px 12px}
.msg{margin:12px 0;border:1px solid var(--ok-line);background:var(--ok-bg);color:var(--ok-ink);border-radius:3px;padding:7px 12px;font-size:13.5px}
.warn2{margin:0 0 12px;border-left:4px solid var(--lab-bar);background:var(--lab-bg);color:var(--lab-ink);padding:6px 12px;font-size:13px}
.list td,.list th{padding:6px 10px;font-size:13.5px}
.list .badge{white-space:normal}
.list td.nw,.list td.mono.nw{white-space:nowrap;word-break:normal}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.pend{color:var(--navy-ink);background:#E6ECF5;border-color:#9FB2D0}
.map td,.map th{padding:3px 10px;font-size:13.5px;vertical-align:middle}
.map select.field{height:28px;width:290px}
.savebar{display:flex;gap:14px;align-items:flex-end;padding:8px 16px 12px;margin-bottom:12px}
.savebar > div{flex:1}
.savebar label{margin-top:0}
.pii{font-size:12.5px;color:var(--ink-2)}
.split{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:14px;min-height:0}
tr.sel td{background:var(--sand-1)}
.counts{display:flex;gap:22px;padding:10px 16px;margin:10px 0 12px}
.counts div{font-size:13px;color:var(--ink-2)}
.counts b{display:block;font-size:20px;color:var(--ink);font-variant-numeric:tabular-nums}
.tabs{display:flex;gap:4px;margin-bottom:8px}
.tabs a{padding:4px 12px;border:1px solid var(--line);border-radius:3px 3px 0 0;font-size:13px;color:var(--ink);text-decoration:none;background:var(--sand-1)}
.tabs a[aria-current=page]{background:#FFFFFF;font-weight:600;color:var(--navy);border-bottom-color:#FFFFFF}
.narr .body{padding:10px 16px 14px;font-size:13.5px}
.narr .text{background:var(--sand-1);border:1px solid var(--line);border-radius:3px;padding:8px 10px;margin:8px 0;white-space:pre-wrap}
.tok{font-family:Consolas,monospace;font-size:12.5px;background:#FFFFFF;border:1px solid var(--line);padding:0 3px}
.small{font-size:12.5px;color:var(--ink-2)}
"""

FILES = [  # (file, by, at, rows, saved, quarantined, status key, extra)
    ("SYNTHETIC_NCRP_PLACEHOLDER_seed11_rows20000.xlsx", "Analyst One", "12 Dec 11:19", "20,000", "2,500", "0", "processing", ""),
    ("SYNTHETIC_district_layout_A.csv", "Reviewer One", "12 Dec 10:52", "–", "–", "–", "mapping", ""),
    ("SYNTHETIC_NCRP_PLACEHOLDER_seed7_rows200.csv", "Analyst One", "12 Dec 10:05", "200", "195", "5", "witherr", ""),
    ("SYNTHETIC_NCRP_PLACEHOLDER_seed3_rows120.xlsx", "Analyst Two", "11 Dec 17:40", "120", "120", "0", "done", ""),
    ("SYNTHETIC_NCRP_PLACEHOLDER_seed2_rows500.xlsx", "Analyst One", "11 Dec 16:02", "500", "250", "0", "failed", ""),
]
MAP_ROWS = [("Ack Number", "Acknowledgement_No", False), ("Reported On", "Complaint_Date_Time", False),
            ("Victim Name", "Complainant_Name", True), ("Victim Phone", "Complainant_Mobile", True),
            ("Victim Mail", "Complainant_Email", True), ("Fraud Site", "Suspect_Website_URL", False),
            ("UPI", "Suspect_UPI_ID", False), ("Amount Lost", "Fraud_Amount", False),
            ("Details", "Crime_Additional_Information", False), ("Status", "Current_NCRP_Status", False),
            ("Extra Column", None, False)]
ROWS = [(2, "SYNTHETIC-2026120100001", "******0101", "done", ""), (3, "", "–", "q", "missing"),
        (4, "SYNTHETIC-2026120100003", "–", "q", "formula"), (5, "SYNTHETIC-2026120100004", "******0138", "done", ""),
        (6, "SYNTHETIC-2026120100005", "–", "q", "long"),
        ]

T = {
    "en": {
        **{k: T01["en"][k] for k in ("lang", "sub", "foot_off", "signout")},
        "note": "WIREFRAME: every file name, number and complaint shown is a SYNTHETIC example.",
        "me": "SYNTHETIC Analyst One", "me_role": "Analyst",
        "nav": ["Intake", "System health"],
        "i_title": "Intake",
        "i_what": "Upload the daily NCRP file (CSV or Excel). THADAM reads it once and then discards it: only its "
                  "fingerprint (SHA-256), name and column names are kept.",
        "i_next": "Complainant name, mobile and e-mail are stored only as fingerprints; the complaint text is stored "
                  "encrypted. Sending the same file twice does nothing new.",
        "choose": "Choose file…", "chosen": "SYNTHETIC_NCRP_PLACEHOLDER_seed11_rows20000.xlsx", "upload": "Upload",
        "limits": "Up to 50 MB and 200,000 rows. Until the real-data checks are done, only SYNTHETIC test files "
                  "are accepted.",
        "ok_msg": "20,000 rows received. They are being saved in the background; this list updates by itself.",
        "recent": "Recent files",
        "cols": ["File (sent by · received)", "Rows", "Saved", "Set aside", "Status", ""],
        "st": {"processing": "Saving: 2,500 of 20,000", "mapping": "Needs column matching",
               "witherr": "Done: 5 rows set aside", "done": "Done", "failed": "Stopped after 3 tries"},
        "open": "Open", "match": "Match columns",
        "m_title": "Match the columns",
        "m_what": "This file has column names THADAM has not seen before. For each column, choose the field it holds. "
                  "You do this once: later files with the same columns are matched automatically.",
        "m_file": "File: SYNTHETIC_district_layout_A.csv · 11 columns",
        "m_place": "Field list: PLACEHOLDER - NOT THE OFFICIAL SCHEMA (owner's working reference until the official "
                   "NCRP column list is received).",
        "m_cols": ["Column in the file", "THADAM field", ""],
        "ignore": "(not used)",
        "pii": "Personal: kept only as a fingerprint",
        "m_name": "Name for this column layout", "m_name_v": "District layout A (SYNTHETIC)",
        "m_save": "Save and process the file",
        "m_keep": "Keep this page open: THADAM did not store the file, so it is sent again from this page after "
                  "saving. If you close the page, choose the file again on Intake.",
        "b_title": "SYNTHETIC_NCRP_PLACEHOLDER_seed7_rows200.csv",
        "b_what": "Received 12 Dec 10:05 from Analyst One · fingerprint 370d5b15…316c7 · column layout: Working "
                  "Reference Schema (PLACEHOLDER)",
        "c_rows": "Rows", "c_saved": "Saved", "c_q": "Set aside", "c_err": "Errors",
        "tabs": ["All rows", "Set aside (5)", "Errors (0)"],
        "r_cols": ["Row", "Acknowledgement No.", "Complainant mobile", "Status", ""],
        "r_st": {"done": "Saved", "q": "Set aside"},
        "reason": {"missing": "Acknowledgement_No is missing",
                   "formula": "Cell in column Suspect_UPI_ID starts like a spreadsheet formula",
                   "long": "Cell in column Crime_Additional_Information is longer than 20000 characters"},
        "show": "Show text",
        "q_help": "Rows set aside are not saved. Correct them in NCRP; they arrive again in a later daily file.",
        "n_title": "Complaint text · SYNTHETIC-2026120100001",
        "n_warn": "The complainant's own name, mobile number and e-mail were replaced. The text may still contain "
                  "other people's personal data. Do not copy it outside THADAM.",
        "n_text": ("I paid Rs 2,000 to quickprofit.desk@labupi after a call from +91 90000 10101. Call me on "
                   "<span class='tok'>[COMPLAINANT_MOBILE]</span> or <span class='tok'>[COMPLAINANT_MOBILE]</span>, "
                   "mail <span class='tok'>[COMPLAINANT_EMAIL]</span>. - <span class='tok'>[COMPLAINANT_NAME]</span>"),
        "n_meta": "Language: English · replaced: mobile 2, e-mail 1, name 1",
        "n_audit": "Opening this text is recorded in the audit log with your name.",
        "close": "Close",
    },
    "ta": {
        **{k: T01["ta"][k] for k in ("lang", "sub", "foot_off", "signout")},
        "note": "வரைவுப் படம்: காட்டப்படும் கோப்புப் பெயர், எண், புகார் அனைத்தும் SYNTHETIC மாதிரிகள்.",
        "me": "SYNTHETIC Analyst One", "me_role": "பகுப்பாய்வாளர்",
        "nav": ["புகார் கோப்புகள்", "அமைப்பு நிலை"],
        "i_title": "புகார் கோப்புகள்",
        "i_what": "தினசரி NCRP கோப்பைப் (CSV அல்லது Excel) பதிவேற்றவும். THADAM அதை ஒருமுறை படித்த பின் நீக்கிவிடும்: "
                  "அதன் கைரேகை (SHA-256), பெயர், நெடுவரிசைப் பெயர்கள் மட்டுமே வைக்கப்படும்.",
        "i_next": "புகார்தாரரின் பெயர், கைபேசி, மின்னஞ்சல் கைரேகையாக மட்டுமே சேமிக்கப்படும்; புகார் உரை மறையாக்கம் "
                  "செய்து சேமிக்கப்படும். அதே கோப்பை மீண்டும் அனுப்பினால் புதிதாக எதுவும் நடக்காது.",
        "choose": "கோப்பைத் தேர்வு செய்க…", "chosen": "SYNTHETIC_NCRP_PLACEHOLDER_seed11_rows20000.xlsx",
        "upload": "பதிவேற்று",
        "limits": "50 MB, 200,000 வரிசைகள் வரை. உண்மைத் தரவுச் சோதனைகள் முடியும் வரை SYNTHETIC சோதனைக் "
                  "கோப்புகள் மட்டுமே ஏற்கப்படும்.",
        "ok_msg": "20,000 வரிசைகள் பெறப்பட்டன. அவை பின்னணியில் சேமிக்கப்படுகின்றன; இந்தப் பட்டியல் தானாகப் புதுப்பிக்கப்படும்.",
        "recent": "சமீபத்திய கோப்புகள்",
        "cols": ["கோப்பு (அனுப்பியவர் · பெற்ற நேரம்)", "வரிசைகள்", "சேமித்தவை", "ஒதுக்கியவை", "நிலை", ""],
        "st": {"processing": "சேமிக்கப்படுகிறது: 20,000-இல் 2,500", "mapping": "நெடுவரிசைப் பொருத்தம் தேவை",
               "witherr": "முடிந்தது: 5 வரிசைகள் ஒதுக்கப்பட்டன", "done": "முடிந்தது",
               "failed": "3 முயற்சிகளுக்குப் பின் நின்றது"},
        "open": "திற", "match": "நெடுவரிசைகளைப் பொருத்து",
        "m_title": "நெடுவரிசைகளைப் பொருத்துக",
        "m_what": "இந்தக் கோப்பில் THADAM முன்பு காணாத நெடுவரிசைப் பெயர்கள் உள்ளன. ஒவ்வொரு நெடுவரிசையும் எந்தப் "
                  "புலத்தைக் கொண்டுள்ளது எனத் தேர்வு செய்க. இது ஒருமுறை மட்டுமே: அதே நெடுவரிசைகள் கொண்ட பின்வரும் "
                  "கோப்புகள் தானாகப் பொருத்தப்படும்.",
        "m_file": "கோப்பு: SYNTHETIC_district_layout_A.csv · 11 நெடுவரிசைகள்",
        "m_place": "புலப் பட்டியல்: PLACEHOLDER - NOT THE OFFICIAL SCHEMA (அதிகாரப்பூர்வ NCRP நெடுவரிசைப் பட்டியல் "
                   "கிடைக்கும் வரை உரிமையாளரின் பணிக் குறிப்பு).",
        "m_cols": ["கோப்பில் உள்ள நெடுவரிசை", "THADAM புலம்", ""],
        "ignore": "(பயன்படுத்தப்படாது)",
        "pii": "தனிப்பட்டது: கைரேகையாக மட்டும்",
        "m_name": "இந்த நெடுவரிசை அமைப்பின் பெயர்", "m_name_v": "District layout A (SYNTHETIC)",
        "m_save": "சேமித்துக் கோப்பைச் செயலாக்கு",
        "m_keep": "இந்தப் பக்கத்தைத் திறந்தே வைக்கவும்: THADAM கோப்பைச் சேமிக்கவில்லை, எனவே சேமித்த பின் இந்தப் "
                  "பக்கத்திலிருந்து மீண்டும் அனுப்பப்படும். பக்கத்தை மூடினால், புகார் கோப்புகள் பக்கத்தில் கோப்பை மீண்டும் தேர்வு செய்க.",
        "b_title": "SYNTHETIC_NCRP_PLACEHOLDER_seed7_rows200.csv",
        "b_what": "12 டிச 10:05-க்கு Analyst One அனுப்பியது · கைரேகை 370d5b15…316c7 · நெடுவரிசை அமைப்பு: Working "
                  "Reference Schema (PLACEHOLDER)",
        "c_rows": "வரிசைகள்", "c_saved": "சேமித்தவை", "c_q": "ஒதுக்கியவை", "c_err": "பிழைகள்",
        "tabs": ["அனைத்து வரிசைகள்", "ஒதுக்கியவை (5)", "பிழைகள் (0)"],
        "r_cols": ["வரிசை", "ஒப்புகை எண்", "புகார்தாரர் கைபேசி", "நிலை", ""],
        "r_st": {"done": "சேமிக்கப்பட்டது", "q": "ஒதுக்கப்பட்டது"},
        "reason": {"missing": "Acknowledgement_No இல்லை",
                   "formula": "Suspect_UPI_ID நெடுவரிசையில் உள்ள கலம் விரிதாள் சூத்திரம் போலத் தொடங்குகிறது",
                   "long": "Crime_Additional_Information நெடுவரிசையில் உள்ள கலம் 20000 எழுத்துகளை விட நீளமானது"},
        "show": "உரை",
        "q_help": "ஒதுக்கப்பட்ட வரிசைகள் சேமிக்கப்படவில்லை. அவற்றை NCRP-இல் திருத்துக; பின்வரும் தினசரி கோப்பில் மீண்டும் வரும்.",
        "n_title": "புகார் உரை · SYNTHETIC-2026120100001",
        "n_warn": "புகார்தாரரின் சொந்தப் பெயர், கைபேசி எண், மின்னஞ்சல் மாற்றப்பட்டன. உரையில் பிறரின் தனிப்பட்ட "
                  "விவரங்கள் இன்னும் இருக்கலாம். THADAM-க்கு வெளியே நகலெடுக்க வேண்டாம்.",
        "n_text": None,
        "n_meta": "மொழி: ஆங்கிலம் · மாற்றப்பட்டவை: கைபேசி 2, மின்னஞ்சல் 1, பெயர் 1",
        "n_audit": "இந்த உரையைத் திறப்பது உங்கள் பெயருடன் தணிக்கைப் பதிவில் பதிவாகும்.",
        "close": "மூடு",
    },
}
T["ta"]["n_text"] = T["en"]["n_text"]  # the complaint text itself is shown as received


def page(t, content):
    en_p, ta_p = ("true", "false") if t["lang"] == "en" else ("false", "true")
    nav = "".join(f"<a href='#'{' aria-current=page' if i == 0 else ''}><span class='n'></span><span>{x}</span></a>"
                  for i, x in enumerate(t["nav"]))
    return f"""<!DOCTYPE html><html lang="{t['lang']}"><head><meta charset="utf-8">
<title>THADAM wireframe 02</title><style>{font_css()}{CSS}{CSS01}{CSS02}</style></head><body>
<header class="band"><div class="brand"><span class="word">THADAM</span><span class="sub">{t['sub']}</span></div>
<div class="who"><span class='me'>{t['me']} <span>· {t['me_role']}</span></span><button class='out'>{t['signout']}</button>
<div class="lang" role="group" aria-label="Language"><button aria-pressed="{en_p}">English</button><button aria-pressed="{ta_p}" lang="ta">தமிழ்</button></div></div></header>
<div></div><div class="main-wrap"><nav aria-label="Main menu">{nav}</nav><main>{content}<div class="note">{t['note']}</div></main></div>
<footer>{t['foot_off']}</footer>{MEASURE}</body></html>"""


def intake(t):
    badge = {"processing": "pend", "mapping": "pend", "witherr": "unk", "done": "ok", "failed": "bad"}
    rows = "".join(
        f"<tr><td><span class='mono'>{f}</span><div class='small'>{by} · {at}</div></td><td class='num'>{n}</td>"
        f"<td class='num'>{s}</td><td class='num'>{qq}</td><td><span class='badge {badge[st]}'>{t['st'][st]}</span></td>"
        f"<td><a class='lnk' href='#'>{t['match'] if st == 'mapping' else t['open']}</a></td></tr>"
        for f, by, at, n, s, qq, st, _ in FILES)
    cols = "".join(f"<th{' class=num' if 1 <= i <= 3 else ''}>{c}</th>" for i, c in enumerate(t["cols"]))
    return page(t, f"""<h1>{t['i_title']}</h1><p class="what">{t['i_what']}</p><p class="next">{t['i_next']}</p>
<div class="box up"><button class="sec">{t['choose']}</button><span class="file mono">{t['chosen']}</span>
<button class="act">{t['upload']}</button></div><p class="small" style="margin:6px 0 0">{t['limits']}</p>
<div class="msg" role="status">{t['ok_msg']}</div>
<div class="box panel list"><h2>{t['recent']}</h2><table><thead><tr>{cols}</tr></thead><tbody>{rows}</tbody></table></div>""")


def mapping(t):
    def opts(code):
        return f"<select class='field'><option>{code or t['ignore']}</option></select>"
    rows = "".join(f"<tr><td class='mono'>{h}</td><td>{opts(c)}</td><td class='pii'>{t['pii'] if p else ''}</td></tr>"
                   for h, c, p in MAP_ROWS)
    cols = "".join(f"<th>{c}</th>" for c in t["m_cols"])
    return page(t, f"""<h1>{t['m_title']}</h1><p class="what">{t['m_what']}</p><p class="next">{t['m_file']}</p>
<p class="warn2">{t['m_place']}</p>
<div class="box savebar"><div><label>{t['m_name']}</label><input class="field" value="{t['m_name_v']}"></div>
<button class="act">{t['m_save']}</button></div>
<div class="box map"><table><thead><tr>{cols}</tr></thead><tbody>{rows}</tbody></table></div>
<p class="small" style="margin:8px 0 0">{t['m_keep']}</p>""")


def batch(t):
    badge = {"done": "ok", "q": "unk"}
    rows = "".join(
        f"<tr{' class=sel' if n == 2 else ''}><td class='num'>{n}</td><td class='mono nw'>{a or '–'}</td><td class='mono nw'>{m}</td>"
        f"<td><span class='badge {badge[s]}'>{t['r_st'][s]}</span>{'<div class=small>' + t['reason'][r] + '</div>' if r else ''}</td>"
        f"<td class=nw>{'<a class=lnk href=#>' + t['show'] + '</a>' if s == 'done' else ''}</td></tr>" for n, a, m, s, r in ROWS)
    cols = "".join(f"<th>{c}</th>" for c in t["r_cols"])
    tabs = "".join(f"<a href='#'{' aria-current=page' if i == 0 else ''}>{x}</a>" for i, x in enumerate(t["tabs"]))
    return page(t, f"""<h1 class="mono" style="font-family:Consolas,monospace;font-size:19px">{t['b_title']}</h1>
<p class="what small">{t['b_what']}</p>
<div class="box counts"><div><b>200</b>{t['c_rows']}</div><div><b>195</b>{t['c_saved']}</div><div><b>5</b>{t['c_q']}</div><div><b>0</b>{t['c_err']}</div></div>
<div class="split"><div><div class="tabs">{tabs}</div><div class="box list"><table><thead><tr>{cols}</tr></thead><tbody>{rows}</tbody></table></div>
<p class="small">{t['q_help']}</p></div>
<div class="box panel narr"><h2>{t['n_title']}</h2><div class="body"><p class="warn2" style="margin:0">{t['n_warn']}</p>
<div class="text">{t['n_text']}</div><div class="small">{t['n_meta']}</div><div class="small" style="margin-top:6px">{t['n_audit']}</div>
<div class="actions" style="margin-top:10px"><button class="sec">{t['close']}</button></div></div></div></div>""")


if __name__ == "__main__":
    for lang in ("en", "ta"):
        for name, fn in (("intake", intake), ("mapping", mapping), ("batch", batch)):
            (OUT / f"{name}-{lang}.html").write_text(fn(T[lang]), encoding="utf-8")
    print("built", sorted(p.name for p in OUT.glob("*-*.html")))
    sys.exit(0)
