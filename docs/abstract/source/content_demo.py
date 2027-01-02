# ---------------- page 1
p = d.add_paragraph(style="Title"); p.add_run("THADAM")
q = para("An officer-controlled AI workbench for cyber patrolling", size=Pt(16), color=RUST); cellpad(q, 0, 4)
q = para("Problem statement: Agentic AI for Cyber Patrolling & Digital Intelligence", name=SANS, size=Pt(9.5), color=GREY); cellpad(q, 0, 0)
q = para("[Team name]  |  [Institution]  |  [Members]  |  [Contact]", name=SANS, size=Pt(9.5), color=GREY); cellpad(q, 0, 10)
p = d.add_paragraph(); p.add_run("Every online scam leaves a ")
t = p.add_run("தடம்"); setfont(t._r.get_or_add_rPr(), "Nirmala UI"); t.font.size = Pt(10.5)
rich(p, " (thadam), a trace: a website, a phone number, a UPI ID. THADAM reads the daily complaint file, follows those traces and hands officers a scored, evidenced case with a draft notice.")
para("**The application is built and running.** This abstract demonstrates it. Follow one complaint, ₹1,48,500 lost to a fake bank page, from the uploaded file to the draft notice. All screenshots in this document were taken directly from the working THADAM prototype, using synthetic case data to protect citizens' privacy.")
shot("home", "The Complaints screen after the daily file was uploaded, with risk levels.", "**Screen 1.** The day's file after upload. Each complaint already has its website and risk level.")
para("AI assists. Transparent rules score. Officers decide.", bold=True, size=Pt(14), color=TEAL).alignment = AL.CENTER

# ---------------- page 2
newpage("From complaint to action")
picture("flow", "Six steps: Read, Connect, Visit, Assess, Decide, Act. Rules and automation do the repetitive work, local AI only suggests, officers make every final decision, and monitoring returns to Visit.")
para("The journey of one complaint, and who does each step", "Caption")
h = d.add_heading("What was asked, and where to see it", 1); h.paragraph_format.space_before = Pt(8)
ROWS = [("a", "Daily NCRP data", "Reads Excel and CSV, including Crime Additional Information and suspect fields", "1"),
 ("b", "Cyber indicators", "Finds websites, handles, phones, emails and payment IDs in Tamil, Tanglish and English", "2"),
 ("c, m", "Correlation", "Matches past cases and look-alikes, and groups websites that share payments or contacts", "3"),
 ("d, n", "Website evidence", "Visits in an isolated browser; saves the page, address, time and SHA-256", "4"),
 ("e, f", "Domain and blacklist", "Registration, hosting, DNS and certificate details; blacklist source, date and reason", "6, 11"),
 ("g, h", "Payment risk", "Payment modes, 16 payment red flags and a weighted payment risk percentage", "5"),
 ("i, j", "Website risk score", "Configurable weighted rules, with a reason for every red flag", "6"),
 ("k, l", "AI type, human check", "Local AI recommends; an officer accepts, corrects or rejects; another approves", "8"),
 ("o", "Draft 79(3)(b) notice", "Written from the approved case and its evidence, in DOCX and PDF", "9"),
 ("p", "Periodic monitoring", "Watches 11 kinds of change and raises alerts; exports to CSV and Excel", "10"),
 ("C", "Expected output", "One consolidated record per website with all 24 fields", "11")]
t = table(len(ROWS) + 1, [0.6, 1.75, W - 3.1, 0.75], "C9C3B4")
for i, row in enumerate([("PS", "Requirement", "What THADAM does", "Screen")] + ROWS):
    for j, x in enumerate(row):
        q = t.cell(i, j).paragraphs[0]; cellpad(q, 4.2, 4.2)
        if i == 0: rich(q, x, name=SANS, size=Pt(9), bold=True, color=GREY)
        else: rich(q, x, size=Pt(10.5), bold=j < 2 or None, color=RUST if j == 0 else TEAL if j == 1 else INK)
        if j == 3: q.alignment = AL.CENTER

# ---------------- the demonstration
step(1, "Read the complaint", "(a) (b)", "The officer opens the complaint. The scam details inside the text are already found, marked and sorted.", True)
shot("text", "The complaint text with the scam details marked.", "**Screen 2a.** The website, UPI ID and phone number are marked. The complainant's own number is replaced.", 5.3)
shot("found", "The list of scam details found, with whose they are and how many other complaints name them.", "**Screen 2b.** The same details, sorted, with whose they are and how many other complaints name them.", 5.0)
step(2, "Connect the cases", "(c) (m)", "One complaint is a clue. Shared payment IDs and phone numbers reveal the network behind it.")
shot("linked", "A linked scam: 15 websites, 173 complaints, and the payment IDs and phone numbers they share.", "**Screen 3.** The UPI ID in this complaint is on 8 websites, inside a group of 15 websites and 173 complaints.", W)

step(3, "Visit the website safely", "(d) (n)", "THADAM's isolated browser opens the site, so the officer never has to. It only looks: no payment, no form, no login.", True)
shot("scampage", "The saved picture of the fake bank page.", "**Screen 4a.** The page as THADAM saved it: a fake bank asking for account number, card number and OTP.", W, (0, 0, .76, .36))
shot("visit", "The visit record: result, addresses, time, title, redirects, stored files and SHA-256.", "**Screen 4b.** The proof kept with it: address, time, redirects, stored files and the SHA-256 fingerprint.", W)

step(4, "Follow the money", "(g) (h)", "The page is checked for every way it asks to be paid. The result uses the problem statement's own table.", True)
shot("payment", "Payment risk table with the fields of the problem statement.", "**Screen 5a.** A “bank” that takes money on a private UPI ID: suspicious payment, three payment red flags.", 4.5)
shot("payflags", "The payment red flags with their reasons.", "**Screen 5b.** Each payment red flag comes with its reason.", 4.2)
step(5, "Score the risk and explain it", "(f) (i) (j)", "Fixed, configurable rules set the score. The AI cannot change it. Every red flag states its reason.", True)
shot("score", "Risk level High, risk score 43.68%, 17 red flags, 39 of 44 checks done, blacklisted.", "**Screen 6a.** The result: level, percentage, red flags found and checks completed.", 6.0)
shot("flags", "Three of the red flags with their reasons.", "**Screen 6b.** Three of the 17 reasons, each confirmed by the officer.", 6.0)

step(6, "Let the AI investigate", "the “agentic” part", "On request, the AI investigator plans its own checks, reads each result and decides what to look at next. It can only look things up.", True)
shot("investigator", "The first three steps the AI investigator took, with its reason for each.", "**Screen 7.** Its first three steps, in its own words: check the visit, find the linked group, trace the payments.", 5.7)
step(7, "Two officers decide", "(k) (l)", "The AI recommends a type. An analyst decides. A different officer must approve, and the system enforces it.")
shot("decision", "The AI suggestion, the officer's decision and the approval.", "**Screen 8.** The AI recommendation, the officer's decision and the second officer's approval.", 5.2)

step(8, "Prepare the notice and evidence", "(n) (o)", "The approved case becomes a draft Section\u00a079(3)(b) notice with a sealed evidence file. THADAM prepares it; the authority issues it.", True)
shot("notice", "The evidence file and the six completed steps of the draft notice.", "**Screen 9a.** Evidence file with its fingerprint, and the six steps to an approved draft.", 4.9)
shot("draft", "Part of the draft notice in English and Tamil.", "**Screen 9b.** From the draft itself, in English and Tamil, ready for legal review.", 5.4)
step(9, "Keep watching", "(p)", "Scammers change details to escape. THADAM checks again and shows what changed.")
shot("watch", "A High alert: the UPI ID on a watched website changed.", "**Screen 10.** A watched shop swapped its UPI ID. THADAM raised a High alert with the old and new values.")

step(10, "One complete record", "C, expected output", "Everything about the website, in the 24 fields the problem statement lists, ready to export to CSV or Excel.", True)
shot("record", "The consolidated record with the 24 fields of the problem statement.", "**Screen 11.** The consolidated record, with a recommended action that a person decides on.", 4.6)

# ---------------- architecture
newpage("How it works inside")
para("Case data, AI model and evidence all stay on the local system. Suspicious websites are opened in a separate browser that cannot see case data.")
picture("architecture", "Officers, THADAM, local AI, records and evidence sit inside one local system. The isolated browser reaches suspicious websites only through a safety gate.")
h = d.add_heading("Why officers can trust it", 1); h.paragraph_format.space_before = Pt(16)
FACTS = [("Fully local", "The AI model runs on the same computer. Complaint data is not sent to any cloud service."),
 ("AI never sets the score", "Weighted rules do. The Wing can change the weights, and a second person must approve the change."),
 ("No one approves their own work", "The database itself refuses it, not just the screen."),
 ("Hard to fool", "Text hidden in a page to mislead the AI is removed and flagged. In our test, 0 of 40 attacks succeeded."),
 ("Unknown never means safe", "A check that could not be completed is shown as Unknown."),
 ("Thoroughly tested", "1,940 backend and 251 screen tests passed on 23 December 2026.")]
t = table(len(FACTS), [2.35, W - 2.35], "C9C3B4")
for i, (a, x) in enumerate(FACTS):
    q = t.cell(i, 0).paragraphs[0]; cellpad(q, 5, 5); rich(q, a, bold=True, color=TEAL)
    q = t.cell(i, 1).paragraphs[0]; cellpad(q, 5, 5); rich(q, x)
q = para("**For officers,** less repetitive checking. **For the Cyber Crime Wing,** linked cases and decisions that can be explained. **For citizens,** a faster path from complaint to action."); q.paragraph_format.space_before = Pt(14)
q = para("**Built with** Python, FastAPI, React, PostgreSQL, Playwright and a locally run Qwen 4B model fine-tuned for complaint reading. The prototype screenshots use synthetic complaints and practice scam websites built for testing; no real person or website is shown.", name=SANS, size=Pt(9.5), color=GREY)
