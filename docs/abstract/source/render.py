"""Draw every diagram of the abstract (HTML -> PNG) with headless Chrome. 1400 px = the text width of the page."""
import pathlib, subprocess, tempfile
HERE = pathlib.Path(__file__).resolve().parent
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
OUT = HERE / "img"; OUT.mkdir(exist_ok=True)
F = (HERE / "fonts").as_uri()
CSS = f"""@font-face{{font-family:S;src:url({F}/SourceSerif4-Regular.ttf)}}@font-face{{font-family:S;font-weight:700;src:url({F}/SourceSerif4-Bold.ttf)}}
*{{box-sizing:border-box;margin:0}}h3,p{{text-wrap:balance}}body{{background:#fff;font-family:'Segoe UI';color:#22201d;position:relative;width:1400px;font-size:25px;line-height:1.2}}
h3{{font-family:S;font-weight:700}}.abs{{position:absolute}}
.r{{background:#eeebe4;border:2.5px solid #77715f}}.a{{background:#fbe9dc;border:3px dashed #b4532a}}.o{{background:#1f5f5b;border:2.5px solid #1f5f5b;color:#fff}}.w{{background:#fff;border:2.5px solid #22201d}}
.box{{position:absolute;border-radius:10px;padding:12px 16px}}
.mid{{display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}}
svg{{position:absolute;left:0;top:0}}"""
DEF = """<defs><marker id=m viewBox="0 0 10 10" refX=9 refY=5 markerWidth=5 markerHeight=5 orient=auto-start-reverse><path d="M0 0L10 5L0 10z" fill="#22201d" stroke=none /></marker></defs>"""
def svg(h, paths):
    p = "".join(f'<path d="{d}" marker-end="url(#m)" {"marker-start=url(#m)" if both else ""} />' for d, both in paths)
    return f'<svg width=1400 height={h} stroke="#22201d" stroke-width=4 fill=none>{DEF}{p}</svg>'
KEY = """<div class=abs style="left:0;width:1400px;bottom:2px;display:flex;justify-content:center;gap:48px">""" + "".join(
    f'<span><i class={c} style="display:inline-block;width:36px;height:24px;border-radius:4px;vertical-align:-4px;margin-right:10px"></i>{t}</span>'
    for c, t in (("r", "Rules and automation"), ("a", "Local AI: suggests only"), ("o", "Officers: every final decision"))) + "</div>"
D = {}

# 1. the journey
steps = [("Read", "Find the traces in each complaint", [("r", "Rules"), ("a", "Local AI")]),
         ("Connect", "Link them to past cases", [("r", "Rules")]),
         ("Visit", "Open the site safely, save proof", [("r", "Automation")]),
         ("Assess", "Score the risk, give reasons", [("r", "Rules score"), ("a", "AI suggests")]),
         ("Decide", "Two officers must agree", [("o", "Officers")]),
         ("Act", "Notice, evidence, monitoring", [("r", "Automation"), ("o", "Officers")])]
b = '<b class=abs style="left:0;top:0;font-size:26px">IN: daily complaint file</b><b class=abs style="right:0;top:0;font-size:26px">OUT: draft notice and sealed evidence</b>'
for i, (n, t, tags) in enumerate(steps):
    x = i * 238
    b += f'<div class="abs w" style="left:{x}px;top:46px;width:210px;height:290px;border-radius:12px;overflow:hidden;text-align:center;padding:16px 8px"><h3 style="font-size:44px;line-height:1;color:#b4532a">{i+1}</h3><h3 style="font-size:35px;line-height:1.25">{n}</h3><p style="margin-top:4px">{t}</p><div class=abs style="left:0;right:0;bottom:0">' + "".join(
        f'<div class={c} style="border-width:{"3px 0 0" if c == "a" else "0"};height:41px;line-height:37px;font-weight:600;font-size:24px">{l}</div>' for c, l in tags) + "</div></div>"
    if i < 5:
        b += f'<div class=abs style="left:{x+212}px;top:176px;width:24px;height:30px;background:#22201d;clip-path:polygon(0 0,100% 50%,0 100%)"></div>'
b += '<svg width=1400 height=420><path d="M1295 340V382H581V358" fill=none stroke="#22201d" stroke-width=3 stroke-dasharray="9 6"/><path d="M581 340l-11 18h22z" fill="#22201d"/></svg><div class=abs style="left:581px;width:714px;top:366px;text-align:center"><span style="background:#fff;padding:0 12px">Monitoring checks the site again and alerts officers</span></div>'
D["flow"] = (460, b + KEY)

# 2. one strip per step: what happens behind the screen
strips = {
 "s1": [("r", "Complaint file", "Excel or CSV"), ("r", "Privacy first", "Complainant's details are masked"), ("a", "Rules + local AI", "Find websites, contacts, payments"), ("r", "Sorted by owner", "Suspect's or victim's")],
 "s2": [("r", "New trace", "Website, phone or UPI ID"), ("r", "Checked", "Past cases, blacklists, look&#8209;alikes"), ("r", "Linked", "Shared payments, contacts, page design"), ("r", "Campaign", "Related sites, with reasons")],
 "s3": [("r", "Web address", "Taken from the case"), ("r", "Isolated browser", "Opens it, away from case data"), ("r", "Look, never touch", "No payment, form or download"), ("r", "Proof saved", "Screenshot, page, date and time")],
 "s4": [("r", "Four checks", "Domain, content, payment, history"), ("r", "Weighted rules", "Serious signs count for more"), ("r", "Risk percentage", "A reason for every red flag"), ("a", "AI suggestion", "Likely website and fraud type")],
 "s5": [("o", "First officer", "Accepts, corrects or rejects"), ("r", "System check", "Same person cannot approve"), ("o", "Second officer", "Approves or sends back"), ("r", "Logged", "Who decided what, and when")],
 "s6": [("r", "Draft notice", "Section&nbsp;79(3)(b), in Word&nbsp;and&nbsp;PDF"), ("o", "Final approval", "By another officer"), ("r", "Sealed evidence", "Any later change is detectable"), ("r", "Site watched", "Alerts on 11 kinds of change")]}
for k, bs in strips.items():
    b = ""
    for i, (c, h, t) in enumerate(bs):
        b += f'<div class="box mid {c}" style="left:{i*358}px;top:0;width:326px;height:122px;padding:6px 10px"><h3 style="font-size:29px;line-height:1.2">{h}</h3><p style="font-size:24px;line-height:1.15">{t}</p></div>'
        if i < 3:
            b += f'<div class=abs style="left:{i*358+331}px;top:47px;width:22px;height:28px;background:#22201d;clip-path:polygon(0 0,100% 50%,0 100%)"></div>'
    D[k] = (124, b)

# 3. architecture
def box(c, x, y, w, h, t, p, big=30):
    return f'<div class="box {c}" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px"><h3 style="font-size:{big}px;line-height:1.15">{t}</h3><p style="margin-top:5px">{p}</p></div>'
b = '<div class=abs style="left:2px;top:20px;width:1132px;height:516px;border:3px dashed #77715f;border-radius:14px;background:#faf8f4"></div><b class=abs style="left:30px;top:2px;background:#22201d;color:#fff;padding:3px 18px;border-radius:7px">Stays inside the local system</b>'
b += box("o", 26, 66, 300, 446, "Officers", "Tamil or English screens<br><br><b>Analyst</b> investigates<br><br><b>Reviewer</b> approves<br><br><b>Admin</b> manages users and rules<br><br><b>Auditor</b> checks the log", 33)
b += box("w", 394, 66, 370, 246, "THADAM", "Reads complaints<br>Links cases and campaigns<br>Scores risk with rules<br>Two-officer approval<br>Prepares notices and alerts", 33)
b += box("r", 828, 66, 288, 246, "Isolated browser", "Opens suspect sites.<br>Cannot see case data.<br><br><b>Safety gate</b><br>Its only way out", 29)
b += box("a", 394, 384, 222, 128, "Local AI", "Reads, suggests, investigates") + box("r", 642, 384, 222, 128, "Records", "Cases and activity log") + box("r", 890, 384, 222, 128, "Evidence", "Fingerprinted files")
b += box("w", 1206, 170, 192, 130, "Internet", "Suspicious websites")
b += svg(540, [("M330 190H390", 1), ("M768 190H828", 1), ("M505 316V380", 1), ("M1116 240H1202", 1), ("M640 316V348H753V380", 0), ("M753 348H1001V380", 0)])
D["architecture"] = (540, b)

# 4. the investigator loop
b = box("w", 0, 70, 236, 130, "Start", "One suspicious website") + box("a", 312, 70, 236, 130, "Choose", "Which check would help most?") + box("r", 624, 70, 236, 130, "Check", "Use one read&#8209;only tool") + box("a", 936, 70, 190, 130, "Think", "Is that enough?") + box("o", 1202, 70, 198, 130, "Officer", "Reads notes, decides")
b += '<div class=abs style="left:430px;width:601px;top:2px;text-align:center"><span style="background:#fff;padding:0 12px">No: choose the next check, up to 12 steps</span></div><b class=abs style="left:1130px;top:88px;width:62px;text-align:center;font-size:24px">Yes</b>'
b = '<svg width=1400 height=70 stroke="#22201d" stroke-width=3 stroke-dasharray="9 6" fill=none><path d="M1031 68V18H430V48"/><path d="M430 68l-11-18h22z" fill="#22201d" stroke=none /></svg>' + b + svg(260, [("M240 135H308", 0), ("M552 135H620", 0), ("M864 135H932", 0), ("M1130 135H1198", 0)])
b += '<div class="abs r" style="left:0;top:222px;width:1400px;height:54px;border-radius:10px;text-align:center;line-height:48px"><b>Its tools:</b> risk score &nbsp;·&nbsp; registration &nbsp;·&nbsp; blacklists &nbsp;·&nbsp; payments &nbsp;·&nbsp; site visit &nbsp;·&nbsp; campaign &nbsp;·&nbsp; linked sites</div>'
D["investigator"] = (278, b)

# 5. growth
g = [("One computer", "Starts with one command. No cloud or per-use AI fees."), ("One office", "Designed to serve several officers over a secure office network."), ("Growing volume", "Designed to add AI capacity, with encrypted backup and recovery.")]
b = ""
for i, (h, t) in enumerate(g):
    b += f'<div class="box w" style="left:{i*484}px;top:{(2-i)*34}px;width:432px;height:{136+i*34}px;border-top:9px solid #1f5f5b"><h3 style="font-size:32px">{h}</h3><p style="margin-top:4px">{t}</p></div>'
b += svg(210, [("M436 140H480", 0), ("M920 140H964", 0)])
D["growth"] = (206, b)

for name, (h, body) in D.items():
    page = OUT / f"{name}.html"
    page.write_text(f"<!doctype html><meta charset=utf-8><style>{CSS}body{{height:{h}px}}</style>{body}", encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2", "--allow-file-access-from-files",
                        f"--user-data-dir={prof}", f"--window-size=1400,{h}", f"--screenshot={OUT / (name + '.png')}", page.as_uri()], check=True, capture_output=True, timeout=60)
    page.unlink()
