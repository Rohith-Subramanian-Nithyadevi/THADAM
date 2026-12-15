# Screen 04: Case view

Status: **built 15 Dec 2026** (`frontend/src/pages/CasePage.tsx`, `EvidenceTab.tsx`). Screenshots of the real app with SYNTHETIC lab data, 1366x768. Tamil is a DRAFT translation.

| Part | Image | What it shows |
|---|---|---|
| Reasons | `04-case-reasons-en.png`, `-ta.png` | Level, score %, red flags found, criteria checked, coverage. Each rule with its reason, weight and PS reference; *Evidence* opens the facts behind it. Confirm or Reject each red flag |
| Website visit | `04-case-visit-en.png` | Screenshot and its SHA-256, result of the visit, addresses, redirects, requests THADAM blocked, stored files; *Visit the website again* |
| Domain | `04-case-domain-en.png` | The 18 PS (e) fields, each with its source, or None / Unknown with the reason; look-alikes |
| Complaint | `04-case-complaint-en.png` | Identifiers found, where and in which role; the complaint text only on request (audited) |
| Evidence and notice | `04-case-evidence-en.png`, `-ta.png` | Sealed bundles with the 12 PS (n) items and the seal check; draft Section 79(3)(b) notice, its files and approval |
| Reviewer approving | `04-case-approve-en.png` | *Approve* or *Return* (a remark is needed to return) |

- The right column always shows the review state, the decision form and the history. The AI and the score only advise.
- Auditor: the same view without any form or Confirm / Reject button. Admin: no access.
- Only actions that work now are offered: "Accept / Reject / Modify the AI classification" appear only once a website has an AI classification (F20).
- Page text, screenshots and names come from untrusted pages. They are shown as text and images only; nothing from a page is run or linked.

Keyboard-only walk (MEASURED 15 Dec, real Chromium 1366x768, SYNTHETIC): sign in, choose and upload a file, queue, open a case, read all five parts, choose a category, save the decision; as Reviewer, approve; as Analyst, make and check a bundle and write a draft notice. No mouse. No sideways scrolling in either language, and no browser console error.
