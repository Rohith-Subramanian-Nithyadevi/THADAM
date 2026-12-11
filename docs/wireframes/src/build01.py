"""Builds wireframe 01 (sign in, code, first-time code setup, Users) as self-contained pages.

Usage: python -I build01.py <out_dir>   (needs the font packages in ./pkgs, see build.py)
Writes login-*, code-*, enrol-*, users-* for en and ta.
"""
import importlib.util
import sys
from pathlib import Path

# Load wireframe 00's build.py by path (a package named "build" may exist in site-packages).
_spec = importlib.util.spec_from_file_location("wf00", Path(__file__).with_name("build.py"))
_wf00 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_wf00)
CSS, OUT, T00, font_css, MEASURE = _wf00.CSS, _wf00.OUT, _wf00.T, _wf00.font_css, _wf00.MEASURE

CSS01 = """
.who{display:flex;align-items:center;gap:14px}
.who .me{color:var(--on-navy);font-size:13px}
.who .me span{color:var(--on-navy-2)}
.who .out{font:inherit;font-size:13px;color:var(--on-navy);background:transparent;border:1px solid var(--on-navy-2);border-radius:3px;padding:4px 10px}
.centre{display:flex;justify-content:center;align-items:flex-start;padding:48px 24px 16px;min-height:0;overflow:auto}
.card{width:480px;padding:22px 26px 20px}
.card.wide{width:640px}
label{display:block;font-weight:600;font-size:13.5px;margin:14px 0 4px}
.field{display:block;width:100%;height:34px;border:1px solid #8C7F6A;border-radius:3px;background:#FFFFFF;padding:0 10px;font:inherit}
.field.code{width:160px;letter-spacing:.3em;font-family:Consolas,monospace;font-size:16px}
.actions{display:flex;align-items:center;gap:16px;margin-top:18px}
.err{margin:14px 0 0;border:1px solid var(--bad-line);background:var(--bad-bg);color:var(--bad-ink);border-radius:3px;padding:8px 12px;font-size:13.5px}
.hint{color:var(--ink-2);font-size:13px;margin:12px 0 0}
ol.steps{margin:12px 0 0;padding-left:22px}
ol.steps li{margin:0 0 12px}
.key{display:inline-block;margin-top:6px;font-family:Consolas,monospace;font-size:17px;letter-spacing:.08em;background:var(--sand-1);border:1px solid var(--line);border-radius:3px;padding:6px 12px}
.kv{color:var(--ink-2);font-size:13px;margin-top:4px}
.qr{border:1px dashed var(--line);border-radius:2px;color:var(--ink-2);font-size:12.5px;padding:8px 12px;margin-top:6px}
.warn{margin-top:4px;border-left:4px solid var(--lab-bar);background:var(--lab-bg);color:var(--lab-ink);padding:6px 12px;font-size:13px}
.users{display:grid;gap:12px}
.users td.nm,.users td.mono{white-space:nowrap}
.addrow{display:flex;gap:14px;align-items:flex-end}
.addrow > div{flex:1}
.addrow label{margin-top:8px}
.addrow .act{height:34px}
.users td,.users th{padding:6px 10px;font-size:13.5px}
.users td.nm{font-weight:600}
.panel .body{padding:4px 16px 14px}
.done{border:1px solid var(--ok-line);background:var(--ok-bg);color:var(--ok-ink);border-radius:3px;padding:6px 12px;font-size:13px;margin:10px 0 2px}
.done .mono{color:var(--ink);background:#FFFFFF;padding:0 4px}
select.field{appearance:none}
"""

T = {
    "en": {
        **{k: T00["en"][k] for k in ("lang", "sub", "foot_off", "admin")},
        "note": "WIREFRAME: every name, key and password shown is a SYNTHETIC example.",
        "l_title": "Sign in",
        "l_what": "Use the user name and password your administrator gave you. "
                  "Next you will need the 6-digit code from the authenticator app on your phone.",
        "user": "User name", "pw": "Password", "cont": "Continue",
        "l_err": "The user name or password is not correct. After 5 wrong tries in a row the account is locked for 15 minutes.",
        "l_help": "Forgot your password or lost your phone? Ask your THADAM administrator.",
        "c_title": "Enter your code",
        "c_what": "Open the authenticator app on your phone and type the 6-digit code it shows for THADAM.",
        "c_field": "6-digit code", "c_btn": "Sign in", "again": "Start again",
        "c_hint": "The code changes every 30 seconds. Each code works only once.",
        "e_title": "Set up your code app",
        "e_what": "This is your first sign-in, or your administrator has reset your code app. Do this once:",
        "e1": "Open an authenticator app on your phone.",
        "e2": "Choose to enter a setup key, and type this key exactly:",
        "e2kv": "Account: THADAM: demo.analyst3 · Type: time-based",
        "qr": "QR code to scan instead of typing: not shown yet. It needs one more package (owner decision, question 2).",
        "e3": "Type the 6-digit code the app now shows:",
        "e_btn": "Confirm and sign in",
        "e_warn": "Do not photograph or share this key. Anyone who has it can make your codes.",
        "nav_admin": ["System health", "Users"],
        "me": "SYNTHETIC Admin", "me_role": "Admin", "signout": "Sign out",
        "u_title": "Users",
        "u_what": "Officer accounts on this computer. Accounts are never deleted: turn one off instead, so the audit log keeps its name.",
        "u_next": "To add an officer, use the form below. They get a one-time password and set up their code app at first sign-in.",
        "u_cols": ["Name", "User name", "Role", "Account", "Code app", ""],
        "roles": {"analyst": "Analyst", "reviewer": "Reviewer", "admin": "Admin", "auditor": "Auditor"},
        "active": "Active", "off": "Turned off", "locked": "Locked until 14:20",
        "set": "Set up", "notset": "Not set up", "change": "Change", "unlock": "Unlock",
        "add_t": "Add a user", "name": "Name shown on screens", "role": "Role", "add_btn": "Add user",
        "added": "Added: SYNTHETIC Analyst Three (demo.analyst3). One-time password: "
                 "<span class='mono'>Xq7-r2Lw9eTn4KzB0pVa</span>. Shown only now: give it to the officer in person.",
        "add_hint": "Change opens: name, role, turn off or on, reset code app, unlock. "
                    "Changing a role or turning an account off signs that officer out.",
    },
    "ta": {
        **{k: T00["ta"][k] for k in ("lang", "sub", "foot_off", "admin")},
        "note": "வயர்ஃப்ரேம்: இங்குள்ள பெயர்கள், சாவி, கடவுச்சொல் அனைத்தும் SYNTHETIC எடுத்துக்காட்டுகள்.",
        "l_title": "உள்நுழைவு",
        "l_what": "உங்கள் நிர்வாகி வழங்கிய பயனர் பெயரையும் கடவுச்சொல்லையும் பயன்படுத்தவும். "
                  "அதன் பிறகு, உங்கள் கைப்பேசியில் உள்ள அங்கீகரிப்புச் செயலி காட்டும் 6 இலக்கக் குறியீடு தேவைப்படும்.",
        "user": "பயனர் பெயர்", "pw": "கடவுச்சொல்", "cont": "தொடரவும்",
        "l_err": "பயனர் பெயர் அல்லது கடவுச்சொல் சரியில்லை. தொடர்ந்து 5 முறை தவறாக உள்ளிட்டால், கணக்கு 15 நிமிடங்களுக்குப் பூட்டப்படும்.",
        "l_help": "கடவுச்சொல் மறந்துவிட்டதா அல்லது கைப்பேசி தொலைந்துவிட்டதா? உங்கள் THADAM நிர்வாகியிடம் கேட்கவும்.",
        "c_title": "உங்கள் குறியீட்டை உள்ளிடவும்",
        "c_what": "உங்கள் கைப்பேசியில் உள்ள அங்கீகரிப்புச் செயலியைத் திறந்து, THADAM-க்குக் காட்டப்படும் 6 இலக்கக் குறியீட்டைத் தட்டச்சு செய்யவும்.",
        "c_field": "6 இலக்கக் குறியீடு", "c_btn": "உள்நுழை", "again": "மீண்டும் தொடங்கு",
        "c_hint": "குறியீடு ஒவ்வொரு 30 விநாடிக்கும் மாறும். ஒவ்வொரு குறியீடும் ஒருமுறை மட்டுமே செல்லும்.",
        "e_title": "குறியீட்டுச் செயலியை அமைக்கவும்",
        "e_what": "இது உங்கள் முதல் உள்நுழைவு, அல்லது உங்கள் நிர்வாகி குறியீட்டுச் செயலியை மீட்டமைத்துள்ளார். இதை ஒருமுறை செய்யவும்:",
        "e1": "உங்கள் கைப்பேசியில் ஓர் அங்கீகரிப்புச் செயலியைத் திறக்கவும்.",
        "e2": "அமைப்புச் சாவியை உள்ளிடும் வசதியைத் தேர்ந்தெடுத்து, இந்தச் சாவியைச் சரியாகத் தட்டச்சு செய்யவும்:",
        "e2kv": "கணக்கு: THADAM: demo.analyst3 · வகை: நேர அடிப்படை",
        "qr": "தட்டச்சுக்குப் பதிலாக ஸ்கேன் செய்ய QR குறியீடு: இப்போது காட்டப்படவில்லை. இதற்கு இன்னொரு தொகுப்பு தேவை (உரிமையாளர் முடிவு, கேள்வி 2).",
        "e3": "செயலி இப்போது காட்டும் 6 இலக்கக் குறியீட்டைத் தட்டச்சு செய்யவும்:",
        "e_btn": "உறுதிசெய்து உள்நுழையவும்",
        "e_warn": "இந்தச் சாவியைப் படம் எடுக்கவோ பகிரவோ வேண்டாம். இது யாரிடம் இருந்தாலும் அவர்களால் உங்கள் குறியீடுகளை உருவாக்க முடியும்.",
        "nav_admin": ["அமைப்பு நிலை", "பயனர்கள்"],
        "me": "SYNTHETIC Admin", "me_role": "நிர்வாகி", "signout": "வெளியேறு",
        "u_title": "பயனர்கள்",
        "u_what": "இந்தக் கணினியில் உள்ள அதிகாரி கணக்குகள். கணக்குகள் ஒருபோதும் நீக்கப்படுவதில்லை: தணிக்கைப் பதிவில் பெயர் நிலைத்திருக்க, கணக்கை முடக்கவும்.",
        "u_next": "ஓர் அதிகாரியைச் சேர்க்க, கீழே உள்ள படிவத்தைப் பயன்படுத்தவும். அவருக்கு ஒருமுறைக் கடவுச்சொல் கிடைக்கும்; முதல் உள்நுழைவில் குறியீட்டுச் செயலியை அமைப்பார்.",
        "u_cols": ["பெயர்", "பயனர் பெயர்", "பங்கு", "கணக்கு", "குறியீட்டுச் செயலி", ""],
        "roles": {"analyst": "பகுப்பாய்வாளர்", "reviewer": "சரிபார்ப்பாளர்", "admin": "நிர்வாகி", "auditor": "தணிக்கையாளர்"},
        "active": "செயலில்", "off": "முடக்கப்பட்டது", "locked": "14:20 வரை பூட்டு",
        "set": "அமைந்தது", "notset": "அமையவில்லை", "change": "மாற்று", "unlock": "பூட்டு நீக்கு",
        "add_t": "பயனரைச் சேர்", "name": "திரையில் காட்டும் பெயர்", "role": "பங்கு", "add_btn": "சேர்",
        "added": "சேர்க்கப்பட்டது: SYNTHETIC Analyst Three (demo.analyst3). ஒருமுறைக் கடவுச்சொல்: "
                 "<span class='mono'>Xq7-r2Lw9eTn4KzB0pVa</span>. இப்போது மட்டுமே காட்டப்படும்: அதை அதிகாரியிடம் நேரில் வழங்கவும்.",
        "add_hint": "‘மாற்று’ திறப்பவை: பெயர், பங்கு, முடக்கு அல்லது இயக்கு, குறியீட்டுச் செயலி மீட்டமைப்பு, பூட்டு நீக்கம். "
                    "பங்கை மாற்றினாலோ கணக்கை முடக்கினாலோ அந்த அதிகாரி வெளியேற்றப்படுவார்.",
    },
}

USERS = [  # (name, user name, role, account state, code app set up, action)
    ("SYNTHETIC Admin", "demo.admin", "admin", "active", True, "change"),
    ("SYNTHETIC Analyst One", "demo.analyst1", "analyst", "active", True, "change"),
    ("SYNTHETIC Analyst Two", "demo.analyst2", "analyst", "locked", True, "unlock"),
    ("SYNTHETIC Auditor", "demo.auditor", "auditor", "off", True, "change"),
    ("SYNTHETIC Reviewer One", "demo.reviewer1", "reviewer", "active", True, "change"),
    ("SYNTHETIC Reviewer Two", "demo.reviewer2", "reviewer", "active", False, "change"),
]


def head(t, signed_in):
    en_p, ta_p = ("true", "false") if t["lang"] == "en" else ("false", "true")
    who = (f"<span class='me'>{t['me']} <span>· {t['me_role']}</span></span><button class='out'>{t['signout']}</button>"
           if signed_in else "")
    return f"""<!DOCTYPE html><html lang="{t['lang']}"><head><meta charset="utf-8">
<title>THADAM wireframe 01</title><style>{font_css()}{CSS}{CSS01}</style></head><body>
<header class="band"><div class="brand"><span class="word">THADAM</span><span class="sub">{t['sub']}</span></div>
<div class="who">{who}<div class="lang" role="group" aria-label="Language"><button aria-pressed="{en_p}">English</button><button aria-pressed="{ta_p}" lang="ta">தமிழ்</button></div></div></header>
<div></div>"""


def plain(t, card, wide=False):
    return head(t, False) + f"""<div class="centre"><main style="padding:0;overflow:visible">
<div class="box card{' wide' if wide else ''}">{card}</div><div class="note">{t['note']}</div></main></div>
<footer>{t['foot_off']}</footer>{MEASURE.replace("querySelector('nav')", "querySelector('nav')||document.body")}</body></html>"""


def login(t):
    return plain(t, f"""<h1>{t['l_title']}</h1><p class="what">{t['l_what']}</p>
<label>{t['user']}</label><input class="field" value="demo.analyst1">
<label>{t['pw']}</label><input class="field" type="password" value="xxxxxxxxxxxx">
<p class="err" role="alert">{t['l_err']}</p>
<div class="actions"><button class="act">{t['cont']}</button></div>
<p class="hint">{t['l_help']}</p>""")


def code(t):
    return plain(t, f"""<h1>{t['c_title']}</h1><p class="what">{t['c_what']}</p>
<label>{t['c_field']}</label><input class="field code" value="" inputmode="numeric">
<div class="actions"><button class="act">{t['c_btn']}</button><a class="lnk" href="#">{t['again']}</a></div>
<p class="hint">{t['c_hint']}</p>""")


def enrol(t):
    return plain(t, f"""<h1>{t['e_title']}</h1><p class="what">{t['e_what']}</p>
<ol class="steps"><li>{t['e1']}</li>
<li>{t['e2']}<br><span class="key">JBSW Y3DP EHPK 3PXP K4ZQ 6MRA</span><div class="kv">{t['e2kv']}</div>
<div class="qr">{t['qr']}</div></li>
<li>{t['e3']}<br><input class="field code" value="" style="margin-top:6px"></li></ol>
<p class="warn">{t['e_warn']}</p>
<div class="actions"><button class="act">{t['e_btn']}</button><a class="lnk" href="#">{t['again']}</a></div>""", wide=True)


def users(t):
    badge = {"active": ("ok", t["active"]), "off": ("unk", t["off"]), "locked": ("bad", t["locked"])}
    rows = "".join(
        f"<tr><td class='nm'>{n}</td><td class='mono'>{u}</td><td>{t['roles'][r]}</td>"
        f"<td><span class='badge {badge[s][0]}'>{badge[s][1]}</span></td><td>{t['set'] if c else t['notset']}</td>"
        f"<td><a class='lnk' href='#'>{t[a]}</a></td></tr>" for n, u, r, s, c, a in USERS)
    cols = "".join(f"<th>{c}</th>" for c in t["u_cols"])
    nav = "".join(f"<a href='#'{' aria-current=page' if i == 1 else ''}><span class='n'></span><span>{x}</span></a>"
                  for i, x in enumerate(t["nav_admin"]))
    content = f"""<h1>{t['u_title']}</h1><p class="what">{t['u_what']}</p><p class="next">{t['u_next']}</p>
<div class="users"><div class="box"><table><thead><tr>{cols}</tr></thead><tbody>{rows}</tbody></table></div>
<div class="box panel"><h2>{t['add_t']}</h2><div class="body">
<div class="done" role="status">{t['added']}</div>
<div class="addrow"><div><label>{t['name']}</label><input class="field" value=""></div>
<div><label>{t['user']}</label><input class="field" value=""></div>
<div><label>{t['role']}</label><select class="field"><option>{t['roles']['analyst']}</option></select></div>
<button class="act">{t['add_btn']}</button></div></div></div></div>
<div class="note">{t['note']}</div>"""
    return head(t, True) + f"""<div class="main-wrap"><nav aria-label="Main menu"><div class='sect' style='margin-top:4px;border-top:0;padding-top:0'>{t['admin']}</div>{nav}</nav><main>{content}</main></div>
<footer>{t['foot_off']}</footer>{MEASURE}</body></html>"""


if __name__ == "__main__":
    for lang in ("en", "ta"):
        t = T[lang]
        for name, fn in (("login", login), ("code", code), ("enrol", enrol), ("users", users)):
            (OUT / f"{name}-{lang}.html").write_text(fn(t), encoding="utf-8")
    print("built", sorted(p.name for p in OUT.glob("*-*.html")))
    sys.exit(0)
