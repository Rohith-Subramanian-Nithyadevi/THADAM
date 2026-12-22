# THADAM: a guide for officers (Analyst and Reviewer)

A short guide to the daily work, task by task. Every screen is explained in full in `docs/APP_GUIDE.md`. Written
22 Dec 2026 for the app as it is today, on **SYNTHETIC** (made-up) practice data only.

**Three rules to keep in mind:**

1. **You decide; THADAM suggests.** Scores come from fixed rules. Anything marked **AI** is a suggestion to check.
   Nothing is blocked, sent or reported by THADAM.
2. **Unknown is not safe.** "Could not check", "Not scored yet" or "Not enough data" means nobody knows yet.
3. **Do not open a suspect website yourself.** THADAM shows website addresses as plain text on purpose. Its own
   locked-down browser visits them for you.

---

## 1. Sign in

1. Open THADAM in the browser on this computer (the address your Admin gives you, for example `http://127.0.0.1:8080`).
2. Type your user name and password, then the 6-digit code from your authenticator app.
3. Five wrong tries lock the account for 15 minutes. If you forget your password, the Admin resets it.
4. **Sign out** (top right) when you leave the computer. Sign-in ends by itself after a while.

The header also has **A / A+ / A++** for text size and **English / தமிழ்**. Both are remembered on this computer.

## 2. Start of the day: Today

**Today** (the first screen) shows what needs a person now. **Every number opens its list, already filtered.**

- *Needs you*: cases to decide by risk level, decisions waiting for a Reviewer's approval, cases a Reviewer returned,
  cases that need further examination.
- *Daily files*: the last files and how far each has got.
- *Watching*: alerts not yet acknowledged, and how many websites are watched.
- *Notices*: drafts waiting for approval by a third person.
- *Could not check*: visits that failed in the last 24 hours. These sites are **Unknown, not safe**.

## 3. Upload the day's NCRP file (Intake)

1. Menu → **Intake** → choose the XLSX or CSV file → **Upload**.
2. If THADAM has not seen this column layout before, match each column once. The layout is remembered.
3. Open the file to watch **Progress**: eight steps, from reading the rows to suggesting a website type. The page
   updates by itself while something is still waiting.
4. Rows that could not be read are **set aside with the reason**. They are not lost; check them in *Rows and set
   aside*.

Uploading the same file twice does not count anything twice.

## 4. Check what was found in each complaint

On the file's **Complaints** tab, each complaint shows what was found, for example "2 websites · 3 payment details ·
1 contact". Look first at **Nothing found** and **AI unsure**.

Open a complaint to see its identifiers in four groups: Websites · Money went to · Contacts · The complainant's own.

- **Confirm** what is right. **Reject** what is wrong, with a reason. **Change whose** if the role is wrong.
- **Add a missed identifier** if you see one in the text. A new website then goes through visits, lookups and scoring
  like the others.
- The complaint text and the suspect details open **only when you ask**. Each opening is recorded in the audit log.
  The text may still name other people, so read only what you need.
- **Ask the AI to read this complaint** gives a short summary and quoted points. It is a suggestion and changes
  nothing.

## 5. Work the Triage queue

Menu → **Triage queue**. One row is **one website in one complaint**, highest risk first.

- Lists: **To decide** · **To approve** · **Returned** · **Further examination** · **Approved** · **All**.
- Filter by risk level, daily file number, or find a website or acknowledgement number. The list stays in the
  address, so Back and reload keep it.
- Keyboard: **J / K** move down and up, **Enter** opens the case.
- The risk shows as words, for example "High 62% · 70% checked". The second number says how much could be checked.
  A low checked share means the score rests on little.

## 6. Decide a case

The case view has seven tabs: **Reasons** · **Payment** · **Website visit** · **Domain** · **Complaint** ·
**Evidence and notice** · **Record**. Read at least the Reasons and the Website visit.

1. **Reasons**: the red flags found (*Red flags*), what could not be checked (*Could not check*) and what was checked
   and not found. **Confirm** or **Reject** each red flag you have looked at, with a remark if useful. "Could not
   check" cannot be confirmed: it is Unknown.
2. **AI suggestion** (top): up to three website types and a fraud type, with the signals used. If the model is not
   sure it says *Suspicious website – category undetermined*.
3. **Your decision** panel: choose one action:
   - Accept the AI classification
   - Reject the AI classification
   - Modify the AI classification
   - Select another category
   - Requires further examination
   - Mark as benign / false positive
   - Add a remark only

   Accepting or changing needs a **Website type**. Fraud type is optional (the list is a PLACEHOLDER).
4. Attach supporting files if needed (PNG, JPEG or PDF). Each is kept unchanged and named by its SHA-256.
5. **Save decision**, or **Save and open next**.

Keys on the case view (press **?** to see them): **J / K** next / previous case · **G** then a letter opens a tab ·
**1-7** picks a decision · **Ctrl + Enter** saves and opens the next case. No key works while you type in a box.

Need a fresh look at the site? **Website visit** tab → **Visit the website again** (one per hour). The **Open the website
profile** link shows everything about the site across all complaints.

## 7. Approve (Reviewer only)

A decision needs a **second person: a Reviewer who did not make it**. THADAM and the database both refuse it
otherwise.

1. Triage queue → **To approve** → open the case.
2. Read the decision, its remarks and evidence.
3. **Approve**, or **Return** with a remark. A returned case goes back to *Returned* for the first officer.

## 8. Notice and evidence

Only after a second person has approved the decision, the case's **Act** panel offers **Notice steps**. Before that,
it says in words what is missing.

1. **Seal evidence**: makes a sealed ZIP of the 12 PS (n) items with every file's hash. You can do this at any time.
2. Notice steps: fill in your details and the legal provisions (typed by you; the official table is not supplied).
   **Check** everything shown before anything is written. Then **Write the draft**.
3. A **third person** approves the draft notice. Then THADAM writes the DOCX and PDF, both marked DRAFT.
4. **THADAM never sends a notice.** Issuing it is done outside THADAM, by the proper authority.

Menu → **Evidence** lists every sealed bundle. There you can check its seal, download it, or get the DRAFT s.63
certificate. **Verify a bundle** checks a ZIP someone gives you: if one byte was changed, it names the file.

## 9. Keep watch (Monitoring)

- Start watching a website from its case (**Watch this website**) or its profile.
- Menu → **Monitoring** → **Alerts**: changes since the last check (new IP, new payment ID on the page, site down…),
  each with a level. **Acknowledge** an alert once you have seen it. "Unknown" is never counted as a change.
- **Watched websites** tab: what is watched and when the next check is due.

## 10. Look something up

- **Search box** (top): an acknowledgement number, website, UPI ID, phone, notice number. Results come in groups,
  with **See all**.
- **Websites**: one row per website, with filters and saved views. The profile has nine tabs, including **Links**:
  a solid line is a strong link (same payment ID, same scam contact); a dashed line is a weak one and proves nothing
  alone.
- **Identifiers**: every phone, UPI ID, account and address, and every complaint that named it.
- **Campaigns**: websites joined by strong links. Split or merge them with a reason.
- **Reports**: every download in one place (records, alert history). Each download is recorded.

## 11. Words you will see

| Word | What it means for you |
|---|---|
| **AI** mark, grey dashed box | A suggestion from the local model. Check it; it decides nothing |
| **Unknown** / **Could not check** | THADAM could not find out. Not safe, not "not found" |
| **Not scored yet** / **Not enough data** | Too little could be checked to give a level. Never read it as Low |
| **PLACEHOLDER** | Not the official list or wording yet; the Wing has to supply it |
| **SYNTHETIC** | Made-up practice data |
| **LAB MODE** | THADAM visits only the made-up scam websites of its practice lab |
| **Strong / weak link** | Strong links group websites into a campaign; weak links never do |
| **Record** | One website in one complaint: the thing you decide |

## 12. If something goes wrong

| You see | Do this |
|---|---|
| "Your session has ended" | Sign in again. Nothing you saved is lost |
| "This screen could not be shown…" with **Reload page** | Press **Reload page** (THADAM was probably updated) |
| A refusal in words, for example "a different Reviewer must approve" | That is the rule working. Ask the right person |
| A step stays on *Waiting* for long | Menu → **System health**, then tell your Admin what it says |
| The local AI is not answering | Everything else still works; AI boxes simply wait |
