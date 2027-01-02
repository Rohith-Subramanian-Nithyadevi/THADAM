# THADAM: a guide for officers (Analyst and Reviewer)

A short guide to the daily work, task by task. Every screen is explained in full in `docs/APP_GUIDE.md`. Written
23 Dec 2026 for the app as it is today, on **SYNTHETIC** (made-up) practice data only.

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
4. **Sign out** (foot of the menu) when you leave the computer. Sign-in ends by itself after a while.

The top bar also has **A / A+ / A++** for text size and **English / தமிழ்**. Both are remembered on this computer.

## 2. Start of the day: Dashboard

The **Dashboard** is the first screen. It shows what needs you now, and every number opens its list.

- **Analyst**: the most urgent complaint with **Open and decide**, the next ones, complaints a Reviewer sent back, rows
  to correct in the newest file, and the watchlist.
- **Reviewer**: decisions, notices and rule changes waiting for approval, high risk complaints nobody has decided, and
  linked scams that are growing.

## 3. Upload the day's NCRP file

1. Complaints → **Upload Excel file** → choose the XLSX or CSV file → **Upload**.
2. If THADAM has not seen this column layout before, match each column once. The layout is remembered.
3. The file is now a line on **Complaints**. Press it to see its complaints. **File details** shows **Progress**: eight steps, from reading the rows to suggesting a website type.
4. Rows that could not be read are under **Rows and corrections**, with the reason. They are not lost. Row 1 of the
   Excel file is the header, so complaint 1 is Excel row 2.

Uploading the same file twice does not count anything twice.

## 4. Find the complaint to work on

Menu → **Complaints**. One row is one complaint: what it is about, money lost, its websites with their risk, and the
status.

- Lists: **All** · **To decide** · **Sent back** · **Waiting for approval** · **Needs more checking** · **Finished** ·
  **No website**.
- Find by complaint number, website or phone, choose one file, or tick **Only high risk that nobody has decided**. The
  list stays in the address, so Back and reload keep it.
- **Not enough data** means too little could be checked. It does not mean safe.

## 5. Read the complaint

Open a complaint. The page has four steps; do them from top to bottom.

1. **What happened**: the facts. The complaint text and the suspect details open **only when you ask**, and each opening
   is recorded in the activity log. They may name other people, so read only what you need.
2. **Scam details found**: websites, where the money went, contacts. **Confirm** what is right, **Reject** what is wrong
   (with a reason), **Change whose** if needed, or add one that was missed.
3. **Website check**: the risk of each website and the main reasons. **See the full check** shows every reason with its
   evidence.
4. **Your decision**: see the next part.

**Ask the AI to read this complaint** gives a short summary and quoted points. It is a suggestion and changes nothing.

## 6. Decide

You decide each website once, in **step 4 of the complaint**. Before you do, open **See the full check** and read at
least the first and the third tab. Its seven tabs: **Reasons** · **Payment** · **Website visit** · **Domain** ·
**Complaint** · **Evidence and notice** · **Record**.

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
5. **Save decision**, or **Save and open next** on the complaint page.

Keys on the full check (press **?** to see them): **G** then a letter opens a tab · **1-7** picks a decision ·
**Ctrl + Enter** saves. No key works while you type in a box.

Need a fresh look at the site? **Website visit** tab → **Visit the website again** (one per hour). The **Open the website
profile** link shows everything about the site across all complaints.

## 7. Approve (Reviewer only)

A decision needs a **second person: a Reviewer who did not make it**. THADAM and the database both refuse it
otherwise.

1. Menu → **Approvals** → **Decisions** → open it.
2. Read the decision, its remarks and evidence.
3. **Approve**, or **Return** with a remark. A returned complaint goes to **Sent back** for the first
   officer. Draft notices and rule changes that wait for you are on the same page.

## 8. Notice and evidence

Only after a second person has approved the decision, the case's **Act** panel offers **Notice steps**. Before that,
it says in words what is missing.

1. **Create evidence file**: makes a sealed ZIP of the 12 PS (n) items with every file's hash. You can do this at any time.
2. Notice steps: fill in your details and the legal provisions (typed by you; the official table is not supplied).
   **Check** everything shown before anything is written. Then **Write the draft**.
3. A **third person** approves the draft notice. Then THADAM writes the DOCX and PDF, both marked DRAFT.
4. **THADAM never sends a notice.** Issuing it is done outside THADAM, by the proper authority.

Menu → **Evidence** lists every evidence file. There you can check it, download it, or get the DRAFT s.63
certificate. **Check a file** checks a ZIP someone gives you: if one byte was changed, it names the file.

## 9. Keep watch (Watchlist)

- Start watching a website from its case (**Watch this website**) or its profile.
- Menu → **Watchlist** → **Changes**: what changed since the last check (new IP, new payment ID on the page, site down…),
  each with a level. **Mark as seen** once you have read it. "Unknown" is never counted as a change.
- **Watched websites** tab: what is watched and when the next check is due.

## 10. Look something up

- **Search box** (top): an acknowledgement number, website, UPI ID, phone, notice number. Results come in groups,
  with **See all**.
- **Websites**: one row per website, with filters and saved views. The profile has **Overview**, **Checks**,
  **Complaints** and **History**. In Checks, **Linked websites**:
  a solid line is a strong link (same payment ID, same scam contact); a dashed line is a weak one and proves nothing
  alone.
- **Scam details**: every phone, UPI ID, account and address, and every complaint that named it.
- **Linked scams**: websites joined by strong links. Split or merge them with a reason.
- **Reports**: every download in one place (records, watchlist changes). One records file holds at most 2,000; narrow
  a longer list by list, risk level or file number. Each download is recorded.
- **Generate report** (on every row of Complaints): a PDF of everything THADAM holds about that complaint, in English or Tamil.
  Choose whether to include the complaint text; that is recorded. Read page 1 first. Unknown means not checked, never safe.
- **Generate all reports** (top right on Complaints): a separate PDF for every complaint in the list you see, also on its
  other pages, in one ZIP. Narrow the list first; at most 100 at a time. You can go on working while they are made.
  `INDEX.csv` in the ZIP lists every complaint and names any report that could not be made.

## 11. Words you will see

| Word | What it means for you |
|---|---|
| **AI** mark, grey dashed box | A suggestion from the local model. Check it; it decides nothing |
| **Unknown** / **Could not check** | THADAM could not find out. Not safe, not "not found" |
| **Not scored yet** / **Not enough data** | Too little could be checked to give a level. Never read it as Low |
| **PLACEHOLDER** | Not the official list or wording yet; the Wing has to supply it |
| **SYNTHETIC** | Made-up practice data |
| **LAB MODE** | THADAM visits only the made-up scam websites of its practice lab, and the practice data is shown. In Offline and Online the practice data is hidden, not deleted |
| **Strong / weak link** | Strong links group websites into a linked scam; weak links never do |
| **Record** | One website in one complaint: the thing you decide |

## 12. If something goes wrong

| You see | Do this |
|---|---|
| "Your session has ended" | Sign in again. Nothing you saved is lost |
| "This screen could not be shown…" with **Reload page** | Press **Reload page** (THADAM was probably updated) |
| A refusal in words, for example "a different Reviewer must approve" | That is the rule working. Ask the right person |
| A step stays on *Waiting* for long | Menu → **Settings** (System health), then tell your Admin what it says |
| The local AI is not answering | Everything else still works; AI boxes simply wait |
