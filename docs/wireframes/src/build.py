"""Builds self-contained wireframe pages (fonts embedded) for wireframe 00.

Usage: python -I build.py <out_dir>
Writes home-en.html, home-ta.html, health-en.html, health-ta.html.
"""
import base64
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKGS = HERE / "pkgs"  # npm pack @fontsource/{noto-sans,noto-serif,noto-sans-tamil,noto-serif-tamil}@5.3.1, extracted here (not committed)
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

FONTS = [
    ("Noto Sans", "noto-sans", "latin"),
    ("Noto Serif", "noto-serif", "latin"),
    ("Noto Sans Tamil", "noto-sans-tamil", "tamil"),
    ("Noto Serif Tamil", "noto-serif-tamil", "tamil"),
]


def font_css() -> str:
    out = []
    for family, pkg, subset in FONTS:
        for weight in (400, 600, 700):
            f = PKGS / pkg / "package" / "files" / f"{pkg}-{subset}-{weight}-normal.woff2"
            data = base64.b64encode(f.read_bytes()).decode()
            out.append(
                f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:normal;"
                f"src:url(data:font/woff2;base64,{data}) format('woff2');}}"
            )
    return "\n".join(out)


# Colours. Every text/background pair used is listed in contrast.py.
CSS = """
:root{
  --navy:#1B2B4B; --navy-ink:#1E3A6E; --on-navy:#FFFFFF; --on-navy-2:#D5DCE8;
  --page:#FBF8F2; --sand-1:#F4EEE3; --sand-2:#E9E0D0; --line:#D8CDB8;
  --ink:#221D16; --ink-2:#5B5145; --trail:#8A7B66;
  --ok-ink:#1D5A33; --ok-bg:#E3F1E7; --ok-line:#7FB08F;
  --bad-ink:#9B2219; --bad-bg:#FBE6E3; --bad-line:#D88F87;
  --unk-ink:#4F473C; --unk-bg:#ECE6DB; --unk-line:#B5A994;
  --lab-ink:#4A3300; --lab-bg:#FCEFC9; --lab-bar:#A86B00;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{font-family:'Noto Sans','Noto Sans Tamil',sans-serif;font-size:14px;line-height:1.45;color:var(--ink);
  background:var(--page);display:grid;grid-template-rows:auto auto 1fr auto;}
h1,.serif{font-family:'Noto Serif','Noto Serif Tamil',serif}
.band{background:var(--navy);color:var(--on-navy);display:flex;align-items:center;justify-content:space-between;
  padding:0 24px;height:56px}
.brand{display:flex;align-items:baseline;gap:14px}
.word{font-family:'Noto Serif',serif;font-weight:700;font-size:22px;letter-spacing:.06em}
.sub{color:var(--on-navy-2);font-size:13px}
.lang{display:flex;border:1px solid var(--on-navy-2);border-radius:3px;overflow:hidden}
.lang button{font:inherit;font-size:13px;padding:5px 12px;border:0;background:transparent;color:var(--on-navy);cursor:pointer}
.lang button[aria-pressed=true]{background:var(--on-navy);color:var(--navy);font-weight:600}
.lab{background:var(--lab-bg);color:var(--lab-ink);border-left:4px solid var(--lab-bar);padding:7px 24px;font-size:13px}
.lab b{font-weight:700}
.main-wrap{display:grid;grid-template-columns:256px 1fr;min-height:0}
nav{background:var(--sand-1);border-right:1px solid var(--line);padding:14px 0;overflow:hidden}
nav a{display:flex;gap:10px;align-items:baseline;padding:5px 16px 5px 15px;color:var(--ink);text-decoration:none;
  border-left:3px solid transparent;font-size:14px}
nav a .n{width:16px;color:var(--ink-2);font-variant-numeric:tabular-nums;flex:none}
nav a[aria-current=page]{background:var(--sand-2);border-left-color:var(--navy);color:var(--navy);font-weight:600}
nav a[aria-current=page] .n{color:var(--navy)}
nav .sect{margin:14px 18px 6px;padding-top:12px;border-top:1px solid var(--line);font-size:12px;font-weight:600;color:var(--ink-2)}
main{padding:20px 32px 16px;overflow:auto;min-height:0}
h1{font-size:24px;font-weight:600;margin:0 0 4px;color:var(--navy)}
.what{margin:0;color:var(--ink)}
.next{margin:2px 0 16px;color:var(--ink-2)}
.next a,.lnk{color:var(--navy-ink);text-decoration:underline;text-underline-offset:2px}
footer{border-top:1px solid var(--line);background:var(--sand-1);color:var(--ink-2);font-size:12.5px;padding:6px 24px}
.badge{display:inline-block;padding:1px 8px;border-radius:2px;font-size:13px;font-weight:600;border:1px solid;white-space:nowrap}
.ok{color:var(--ok-ink);background:var(--ok-bg);border-color:var(--ok-line)}
.bad{color:var(--bad-ink);background:var(--bad-bg);border-color:var(--bad-line)}
.unk{color:var(--unk-ink);background:var(--unk-bg);border-color:var(--unk-line)}
.box{background:#FFFFFF;border:1px solid var(--line);border-radius:3px}
.overall{display:flex;align-items:center;gap:14px;padding:12px 16px;margin-bottom:14px}
.overall .grow{flex:1}
.overall .time{color:var(--ink-2);font-size:13px}
button.act{font:inherit;font-size:13.5px;font-weight:600;background:var(--navy);color:var(--on-navy);border:0;border-radius:3px;padding:7px 14px}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:8px 14px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--sand-1);font-size:13px;font-weight:600;color:var(--ink)}
tr:last-child td{border-bottom:0}
td.part{width:230px;font-weight:600}
td.st{width:190px}
.legend{margin-top:10px;color:var(--ink-2);font-size:12.5px}
.note{margin-top:12px;font-size:12px;color:var(--ink-2);border:1px dashed var(--line);border-radius:2px;padding:4px 10px;display:inline-block}
/* trail */
.trail{position:relative;display:grid;grid-template-columns:repeat(5,1fr);padding:22px 8px 16px;margin-bottom:14px}
.trail:before{content:'';position:absolute;left:calc(10% + 8px);right:calc(10% + 8px);top:29px;border-top:2px dotted var(--trail)}
.step{position:relative;text-align:center;padding:0 8px}
.mark{width:14px;height:14px;border-radius:2px;background:var(--navy);margin:0 auto 10px;position:relative;box-shadow:0 0 0 4px #FFFFFF}
.step .lbl{font-weight:600;font-size:14px}
.step .cnt{font-size:30px;font-weight:700;line-height:1.15;color:var(--ink);font-variant-numeric:tabular-nums;margin:2px 0}
.step .sub2{color:var(--ink-2);font-size:12.5px}
.step .flag{font-size:12.5px;font-weight:600;color:var(--ink);margin-top:4px}
.step .go{font-size:12.5px;margin-top:6px;display:inline-block}
.panels{display:grid;grid-template-columns:1.25fr 1fr;gap:16px}
.panel h2{font-family:'Noto Serif','Noto Serif Tamil',serif;font-size:16px;font-weight:600;color:var(--navy);margin:0;padding:10px 16px;border-bottom:1px solid var(--line)}
.rows{padding:2px 16px}
.row{display:flex;justify-content:space-between;gap:12px;padding:7px 0;border-bottom:1px solid var(--sand-2)}
.row:last-child{border-bottom:0}
.row .v{font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.mono{font-family:Consolas,monospace;font-size:12.5px}
"""

T = {
    "en": {
        "lang": "en",
        "sub": "Cyber Patrol Workbench · Tamil Nadu Police, Cyber Crime Wing",
        "lab": "<b>LAB MODE.</b> Practice data only: every complaint and website here is SYNTHETIC. "
               "Only the local scam lab is reached; no real website is visited.",
        "nav": ["Home", "Intake", "Triage queue", "Campaigns", "Notices and evidence", "Monitoring"],
        "admin": "Administration",
        "adminnav": ["System health", "Rules and weights", "Sources", "Templates", "Users", "Audit log"],
        "foot_lab": "Runs on this computer only · Internet: lab only (synthetic sites) · "
                    "Decision support only: an officer verifies every result",
        "foot_off": "Runs on this computer only · Internet: off · "
                    "Decision support only: an officer verifies every result",
        # health
        "h_title": "System health",
        "h_what": "Shows whether each part of THADAM is running right now.",
        "h_next": "If a part still shows Not working after you press Check again, tell your system administrator.",
        "h_overall": "All parts needed for daily work are working.",
        "h_time": "Checked at 14:05",
        "h_btn": "Check again",
        "h_cols": ["Part", "Status", "What this means"],
        "ok": "Working", "bad": "Not working", "unk": "Could not check",
        "h_rows": [
            ("Database", "ok", "Records can be saved and read."),
            ("Job queue", "ok", "Background jobs can be started."),
            ("Background worker", "ok", "A background worker answered."),
            ("Scheduler", "ok", "Timed jobs last ran 12 seconds ago."),
            ("Local AI model", "bad", "Not running. AI suggestions are off; scoring and everything else still work."),
            ("Evidence file storage", "ok", "Evidence files can be saved."),
        ],
        "h_legend": "Working: checked just now and fine. Not working: checked and failed. "
                    "Could not check: the check itself could not run; treat it as Not working.",
        # home
        "m_title": "Today's work",
        "m_what": "Shows where every complaint is in the five steps. Numbers are counted from the database each time this page opens.",
        "m_next": "Next: open <a href='#'>2 Triage queue</a> to check the 18 cases waiting for you.",
        "steps": [
            ("Received", "1,240", "complaints imported", "86 today", "1 Intake"),
            ("Checked", "312", "websites looked up", "14 could not be reached", "1 Intake"),
            ("Scored", "298", "risk score worked out", "22 not enough data", "2 Triage queue"),
            ("Verified", "176", "checked by an officer", "18 waiting for you", "2 Triage queue"),
            ("Actioned", "141", "action recorded", "9 notices approved", "4 Notices and evidence"),
        ],
        "wait_t": "Waiting for you",
        "wait": [("Cases to review", "18"), ("Notices waiting for a second reviewer", "3"),
                 ("Websites that could not be checked", "14")],
        "imp_t": "Last import",
        "imp": [("File", "<span class='mono'>SYNTHETIC_ncrp_2026-12-12.csv</span>"), ("Rows read", "86"),
                ("Rows rejected", "0"), ("Finished at", "10:42")],
        "note": "WIREFRAME: the numbers on this page are examples, not real data.",
    },
    "ta": {
        "lang": "ta",
        "sub": "இணையக் கண்காணிப்புப் பணிமேடை · தமிழ்நாடு காவல்துறை, சைபர் குற்றப் பிரிவு",
        "lab": "<b>பயிற்சி முறை.</b> இங்குள்ள அனைத்துப் புகார்களும் இணையதளங்களும் SYNTHETIC (செயற்கைத்) தரவு. "
               "உள்ளூர் மோசடி ஆய்வகம் மட்டுமே அணுகப்படுகிறது; உண்மையான இணையதளம் எதுவும் பார்க்கப்படுவதில்லை.",
        "nav": ["முகப்பு", "புகார் பெறுதல்", "முன்னுரிமை வரிசை", "மோசடித் தொடர்புகள்", "அறிவிப்புகள், சான்றுகள்", "கண்காணிப்பு"],
        "admin": "நிர்வாகம்",
        "adminnav": ["அமைப்பு நிலை", "விதிகளும் எடைகளும்", "தரவு மூலங்கள்", "வார்ப்புருக்கள்", "பயனர்கள்", "தணிக்கைப் பதிவு"],
        "foot_lab": "இந்தக் கணினியில் மட்டுமே இயங்குகிறது · இணையம்: ஆய்வகம் மட்டும் (செயற்கைத் தளங்கள்) · "
                    "முடிவெடுக்க உதவி மட்டுமே: ஒவ்வொரு முடிவையும் ஓர் அதிகாரி சரிபார்க்கிறார்",
        "foot_off": "இந்தக் கணினியில் மட்டுமே இயங்குகிறது · இணையம்: அணைக்கப்பட்டுள்ளது · "
                    "முடிவெடுக்க உதவி மட்டுமே: ஒவ்வொரு முடிவையும் ஓர் அதிகாரி சரிபார்க்கிறார்",
        "h_title": "அமைப்பு நிலை",
        "h_what": "THADAM-இன் ஒவ்வொரு பகுதியும் இப்போது இயங்குகிறதா என்பதைக் காட்டுகிறது.",
        "h_next": "மீண்டும் சரிபார்த்த பிறகும் ஒரு பகுதி இயங்கவில்லை எனில், உங்கள் அமைப்பு நிர்வாகியிடம் தெரிவிக்கவும்.",
        "h_overall": "அன்றாடப் பணிக்குத் தேவையான அனைத்துப் பகுதிகளும் இயங்குகின்றன.",
        "h_time": "சரிபார்த்த நேரம் 14:05",
        "h_btn": "மீண்டும் சரிபார்",
        "h_cols": ["பகுதி", "நிலை", "இதன் பொருள்"],
        "ok": "இயங்குகிறது", "bad": "இயங்கவில்லை", "unk": "சரிபார்க்க இயலவில்லை",
        "h_rows": [
            ("தரவுத்தளம்", "ok", "பதிவுகளைச் சேமிக்கவும் படிக்கவும் முடிகிறது."),
            ("பணி வரிசை", "ok", "பின்னணிப் பணிகளைத் தொடங்க முடிகிறது."),
            ("பின்னணிச் செயலி", "ok", "ஒரு பின்னணிச் செயலி பதிலளித்தது."),
            ("நேர அட்டவணையாளர்", "ok", "நேரப் பணிகள் 12 விநாடிகளுக்கு முன் இயங்கின."),
            ("உள்ளூர் AI மாதிரி", "bad", "இயங்கவில்லை. AI பரிந்துரைகள் இல்லை; மதிப்பெண் கணிப்பு உட்பட மற்ற அனைத்தும் இயங்குகின்றன."),
            ("சான்றுக் கோப்புச் சேமிப்பு", "ok", "சான்றுக் கோப்புகளைச் சேமிக்க முடிகிறது."),
        ],
        "h_legend": "இயங்குகிறது: இப்போது சரிபார்க்கப்பட்டது, சரியாக உள்ளது. இயங்கவில்லை: சரிபார்க்கப்பட்டது, தோல்வி. "
                    "சரிபார்க்க இயலவில்லை: சரிபார்ப்பே நடக்கவில்லை; இயங்கவில்லை என்றே கருதவும்.",
        "m_title": "இன்றைய பணி",
        "m_what": "ஒவ்வொரு புகாரும் ஐந்து படிகளில் எங்கே உள்ளது என்பதைக் காட்டுகிறது. இந்தப் பக்கம் திறக்கும் ஒவ்வொரு முறையும் எண்ணிக்கைகள் தரவுத்தளத்திலிருந்து கணக்கிடப்படுகின்றன.",
        "m_next": "அடுத்து: உங்களுக்காகக் காத்திருக்கும் 18 வழக்குகளைச் சரிபார்க்க <a href='#'>2 முன்னுரிமை வரிசை</a> திறக்கவும்.",
        "steps": [
            ("பெறப்பட்டவை", "1,240", "பதிவேற்றிய புகார்கள்", "இன்று 86", "1 புகார் பெறுதல்"),
            ("சோதிக்கப்பட்டவை", "312", "பதிவுசெய்து ஆராயப்பட்ட இணையதளங்கள்", "14 அணுக இயலவில்லை", "1 புகார் பெறுதல்"),
            ("மதிப்பிடப்பட்டவை", "298", "இடர் மதிப்பெண் கணக்கிடப்பட்டது", "22 போதிய தரவு இல்லை", "2 முன்னுரிமை வரிசை"),
            ("சரிபார்க்கப்பட்டவை", "176", "அதிகாரியால் சரிபார்க்கப்பட்டது", "18 உங்களுக்காகக் காத்திருக்கின்றன", "2 முன்னுரிமை வரிசை"),
            ("நடவடிக்கை", "141", "நடவடிக்கை பதிவானது", "9 அறிவிப்புகள் அங்கீகரிக்கப்பட்டன", "4 அறிவிப்புகள், சான்றுகள்"),
        ],
        "wait_t": "உங்களுக்காகக் காத்திருப்பவை",
        "wait": [("சரிபார்க்க வேண்டிய வழக்குகள்", "18"), ("இரண்டாவது சரிபார்ப்பாளருக்குக் காத்திருக்கும் அறிவிப்புகள்", "3"),
                 ("சோதிக்க இயலாத இணையதளங்கள்", "14")],
        "imp_t": "கடைசிப் பதிவேற்றம்",
        "imp": [("கோப்பு", "<span class='mono'>SYNTHETIC_ncrp_2026-12-12.csv</span>"), ("படித்த வரிசைகள்", "86"),
                ("நிராகரித்த வரிசைகள்", "0"), ("முடிந்த நேரம்", "10:42")],
        "note": "வயர்ஃப்ரேம்: இந்தப் பக்கத்தில் உள்ள எண்கள் எடுத்துக்காட்டுகள், உண்மையான தரவு அல்ல.",
    },
}

MEASURE = """
<script>
document.fonts.ready.then(function(){
  var r = {vw: innerWidth, vh: innerHeight,
    pageScrollW: document.documentElement.scrollWidth, pageScrollH: document.documentElement.scrollHeight};
  var m = document.querySelector('main');
  r.mainOverflowY = m.scrollHeight - m.clientHeight;
  var n = document.querySelector('nav');
  r.navOverflowY = n.scrollHeight - n.clientHeight;
  r.navWrapped = Array.from(n.querySelectorAll('a')).filter(function(a){return a.getBoundingClientRect().height > 34;})
      .map(function(a){return a.textContent.trim();});
  r.clippedX = Array.from(document.querySelectorAll('body *')).filter(function(e){
      return e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible';})
      .map(function(e){return e.tagName + '.' + e.className;});
  r.fonts = Array.from(document.fonts).filter(function(f){return f.status==='loaded';}).length;
  document.documentElement.setAttribute('data-fit', JSON.stringify(r));
});
</script>
"""


def shell(t, active, mode, content):
    nav = []
    for i, label in enumerate(t["nav"]):
        num = "" if i == 0 else str(i)
        cur = " aria-current='page'" if active == ("home" if i == 0 else None) else ""
        nav.append(f"<a href='#'{cur}><span class='n'>{num}</span><span>{label}</span></a>")
    nav.append(f"<div class='sect'>{t['admin']}</div>")
    for i, label in enumerate(t["adminnav"]):
        cur = " aria-current='page'" if (active == "health" and i == 0) else ""
        nav.append(f"<a href='#'{cur}><span class='n'></span><span>{label}</span></a>")
    en_p, ta_p = ("true", "false") if t["lang"] == "en" else ("false", "true")
    lab = f"<div class='lab' role='status'>{t['lab']}</div>" if mode == "lab" else "<div></div>"
    foot = t["foot_lab"] if mode == "lab" else t["foot_off"]
    return f"""<!DOCTYPE html><html lang="{t['lang']}"><head><meta charset="utf-8">
<title>THADAM wireframe</title><style>{font_css()}{CSS}</style></head><body>
<header class="band"><div class="brand"><span class="word">THADAM</span><span class="sub">{t['sub']}</span></div>
<div class="lang" role="group" aria-label="Language"><button aria-pressed="{en_p}">English</button><button aria-pressed="{ta_p}" lang="ta">தமிழ்</button></div></header>
{lab}
<div class="main-wrap"><nav aria-label="Main menu">{''.join(nav)}</nav><main>{content}</main></div>
<footer>{foot}</footer>{MEASURE}</body></html>"""


def health(t):
    rows = "".join(
        f"<tr><td class='part'>{p}</td><td class='st'><span class='badge {s}'>{t[s]}</span></td><td>{d}</td></tr>"
        for p, s, d in t["h_rows"])
    return f"""<h1>{t['h_title']}</h1><p class="what">{t['h_what']}</p><p class="next">{t['h_next']}</p>
<div class="box overall"><span class="badge ok">{t['ok']}</span><span class="grow">{t['h_overall']}</span>
<span class="time">{t['h_time']}</span><button class="act">{t['h_btn']}</button></div>
<div class="box"><table><thead><tr><th>{t['h_cols'][0]}</th><th>{t['h_cols'][1]}</th><th>{t['h_cols'][2]}</th></tr></thead>
<tbody>{rows}</tbody></table></div><p class="legend">{t['h_legend']}</p>"""


def home(t):
    steps = "".join(
        f"<div class='step'><div class='mark'></div><div class='lbl'>{a}</div><div class='cnt'>{b}</div>"
        f"<div class='sub2'>{c}</div><div class='flag'>{d}</div><a class='go lnk' href='#'>{e}</a></div>"
        for a, b, c, d, e in t["steps"])
    wait = "".join(f"<div class='row'><span>{k}</span><span class='v'>{v}</span></div>" for k, v in t["wait"])
    imp = "".join(f"<div class='row'><span>{k}</span><span class='v'>{v}</span></div>" for k, v in t["imp"])
    return f"""<h1>{t['m_title']}</h1><p class="what">{t['m_what']}</p><p class="next">{t['m_next']}</p>
<div class="box trail">{steps}</div>
<div class="panels"><div class="box panel"><h2>{t['wait_t']}</h2><div class="rows">{wait}</div></div>
<div class="box panel"><h2>{t['imp_t']}</h2><div class="rows">{imp}</div></div></div>
<div class="note">{t['note']}</div>"""


if __name__ == "__main__":  # build01.py imports the shared parts without building wireframe 00
    for lang in ("en", "ta"):
        t = T[lang]
        (OUT / f"home-{lang}.html").write_text(shell(t, "home", "lab", home(t)), encoding="utf-8")
        (OUT / f"health-{lang}.html").write_text(shell(t, "health", "offline", health(t)), encoding="utf-8")
    print("built", sorted(p.name for p in OUT.glob("*.html")))
