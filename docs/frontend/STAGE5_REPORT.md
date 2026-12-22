# Frontend upgrade, Stage 5: website investigation workspace (report)

22 Dec 2026. Design: `STAGE2_DESIGN.md` S6-S9, W5-W8 (approved, DECISIONS C55). Decision record: DECISIONS C57. Not committed.

## 1 Feature and status

A list of websites, one profile per website that brings every part of the investigation together, an Identifiers
explorer, a link picture, and look-alikes shown side by side. Backend B5, B6, B7 plus one more read route
(`GET /websites/{id}`, see below). **DONE** for the agreed scope since the dev-DB repair (22 Dec, owner approved; see the
end of section 4). Earlier note, kept for the record:

- The website profile works in the tests but **could not be checked by eye on the dev database**. That database still
  has the draft campaign tables (section 5), so the profile answers with an error there. This needs the owner's
  approval (section 7).
- The Identifiers sightings list has no text snippet. That is on purpose: the complaint page shows the text to
  officers only.

## 2 What now works

**Backend additions (all read-only and additive; no table, migration or pipeline step changed):**

| What | Route | Who | Notes |
|---|---|---|---|
| B6 websites | `GET /websites` | Analyst, Reviewer, Auditor | One row per registrable domain that has records. It shows addresses, complaints, review counts (same rule as the triage queue), lead score, status, blacklist, last visit (or "waiting"), watching, and the AI type. Filters: level (incl. not scored), status, blacklist, last visit (incl. none / waiting), review, watching, find. Order: risk / complaints / newest / name. 50 a page, at most 200 |
| Profile (**new, not in the Stage 1 list**) | `GET /websites/{id}` | Analyst, Reviewer, Auditor | The id may be the URL or the domain; both give the same answer. Returns the header (status, watching, campaign), every address with its own score and visit, the records with their step, the latest AI suggestion, and one history (visits, scores, lookups, blacklist checks, decisions, approvals, changes seen, sealed bundles, draft notices; newest 300) |
| B7 links | `GET /websites/{id}/links` | Analyst, Reviewer, Auditor | Active `app.edge` rows of the site's domains: type, strength, the other site, proof on each side, first / last seen |
| B5 identifiers | `GET /indicators`, `GET /indicators/{id}/sightings` | Analyst, Reviewer, Auditor | Filters: type, find, only repeated. Order: complaints / newest / value. Counts by type. Sightings: complaint, field, method, whose, when, the newest officer mark |

I added `GET /websites/{id}` because the profile needs one place for its header, addresses and history. Without it,
the page would have to make nine calls and stitch them together. It is read-only and adds nothing to any table.
The Stage 1 list did not have it, so I list it here and in C57.

**Screens (menu group Investigate: Websites, Identifiers, Campaigns):**

- **Websites** `/websites`:
  - Columns: risk (meter + level word + % + how much was checked), website + number of addresses, complaints, type
    (marked "AI"), payment risk, status, blacklist, last visit, review.
  - Every filter and the order live in the address, so Back, bookmarks and a new tab keep them.
  - "Saved views" keeps a named filter in this browser only, and the page says so.
  - A site without enough checks says "Not scored yet", never Low.
- **Website profile** `/websites/{id}`:
  - The header shows status, watching, campaign (a link that opens that campaign), the address picker, risk meter,
    numbers and the last visit.
  - The address picker (`?a=`) chooses which address the per-address tabs show. The page says which parts are per
    address and which are per website.
  - Nine tabs, kept in `?tab=`:
    - *Summary*:
      - The red flags found, heaviest first, in the rules' own words (not AI text). Each line opens its tab.
      - The status line and strong links.
      - The latest screenshot with its SHA-256.
      - The AI website-type suggestion, marked as a suggestion with model, time and prompt version.
      - The officers' decisions with links to each case.
      - The watch box.
    - *Visits* = the case view's Visit part.
    - *Domain* = the case view's Domain part (18 PS (e) fields, look-alikes) and the investigator box.
    - *Blacklist* = the Blacklist box.
    - *Payment* = the Payment tab.
    - *Risk* = the Reasons part (all 37 PS (i) checks).
    - *Links* = table or picture. Weak links are hidden until asked for, and the page says how many are hidden. A
      note says a weak link proves nothing on its own.
    - *Complaints* = every complaint that named the site, linked to the complaint page and to its case.
    - *History* = the time-ordered list above.
  - No decision control is on this page. Decisions stay on the case page.
- **Identifiers** `/identifiers`:
  - Type chips with counts, find, "only those in more than one complaint", order, pages.
  - The normalised value is the link. The first written form is shown only as a note ("First written as:").
- **One identifier** `/identifiers/{id}`:
  - Every complaint that named it: where (in the text, or which form field), how it was found (text rules / form
    field / text model / officer), whose, the officer's mark, and when.
  - A link to the website profile when the identifier is a web address or domain.
- **Link picture** (`src/ui/LinkGraph.tsx`, own SVG):
  - This site in the centre. A solid line is a strong link and a dashed line is a weak one; each edge also says it in
    words.
  - At most 16 sites are drawn; the rest are counted below the picture. One summary sentence is given for screen
    readers.
- **Look-alikes side by side** (`src/ui/SideBySide.tsx`) on the case view's Domain tab:
  - The two names are lined up letter by letter. Letters that differ are bold and underlined.
  - Only spelling matches get it (TLD variant, edit distance, Jaro-Winkler, confusable skeleton, permutation). A
    brand lure or a picture match shows "–".
  - Screen readers hear "a compared with b: N letters differ".
- **Campaigns**: `/campaigns?id=N` opens that campaign straight away (used by the profile header).
- **Case view**: a link "Open the website profile" under the title.
- English and Tamil for every new word. Everything uses the C48-C50 look: Noto only, navy, white cards, words with
  every colour, 44 px targets.

## 3 How to try it

1. `.\scripts\start.ps1 -Lab`, then sign in as a SYNTHETIC analyst (`demo-accounts.txt`).
2. Menu → Investigate → **Websites**. Choose Risk level = High, then Save this view. Open a site.
3. On the profile, try each tab and the address picker. Then go to Links → Picture.
   *On the current dev database the profile shows an error until the campaign tables are repaired (section 7).*
4. Menu → **Identifiers**. Tick "only those in more than one complaint" and open one. Follow its complaints.
5. Open a case that has a look-alike (lab: `kyc-update-labbank.test`, case 9). Go to the Domain tab: a brand lure shows
   "–" in Side by side.

## 4 Test results (real output)

- Backend `tests/test_websites.py`: **22 passed** (22 Dec; 23 after the mutation fixes below). They cover:
  - list counts equal the triage queue's;
  - the listed score equals the score route;
  - risk order;
  - nothing is Low before scoring, and no "success" before a visit;
  - visit none / waiting counts;
  - every filter and page;
  - bad filters → 422;
  - review counts follow decisions;
  - the profile is the same from the URL or the domain id;
  - history order and the decision author;
  - not a website → 422, missing → 404;
  - ring links equal the campaign route's, and the campaign code is in the profile;
  - a site without links;
  - identifiers and sightings;
  - Admin → 403, signed out → 401.
- Backend, the new routes with their neighbours (`test_websites`, `test_triage`, `test_campaign`,
  `test_complaint_api`, 22 Dec): **66 passed**, 1 warning, 5 min 30 s.
- UI (node:22.24.0): typecheck clean, **22 files, 197 tests passed** (was 186). New:
  - `websites.test.tsx` (9): list, filters + saved view, profile summary, address picker, links, complaints and
    history, refused, identifiers list, one identifier, letter alignment;
  - the case look-alike test;
  - the router role table and the menu.
- Browser (lab, SYNTHETIC analyst, 22 Dec):
  - Websites list: 27 SYNTHETIC sites, risk words, AI marked, an unscored site never Low.
  - Identifiers and one identifier work.
  - Side by side works; a brand lure shows "–".
  - Tamil at 375 px: no sideways scroll on Websites, Identifiers or one identifier, and no touch target under 44 px
    outside the tables.
  - The viewport was reset to desktop and the language to English afterwards.
  - **Website profile: error on the dev DB** (section 5).
- Mutation check `backend/tools/mutate_websites.sh` (22 Dec): first run 8 of 12 caught. Four tests were too weak and
  were strengthened:
  - a returned approval is to-decide again;
  - the risk order is checked on rows with different levels (the lab scores too few sites to show it);
  - a link switched off disappears;
  - "not a website" is checked on a fixture that surely has a UPI ID (before, the test could skip itself).
  One mutation was equivalent (a phone number has no domain, so it is refused either way) and was replaced.
  Second run: **12 of 12 caught**. `test_websites.py` is now **23 passed**.
- Full `scripts/test.ps1` (22 Dec, after all Stage 5 changes and the dev-DB repair): backend **1854 passed**, 1 warning,
  52 min 30 s; UI 197 passed (in the image build); capture isolation **20/20**; exit 0.

- **After the repair (22 Dec, owner approved):** the draft campaign tables were backed up (SYNTHETIC rows, scratchpad
  only), dropped, and re-created from 0020 and 0022's own SQL in one transaction. The next `campaign_tick` succeeded:
  931 links, 2 campaigns, 19 member websites (MEASURED). In the browser, the profile of `quickprofit-trade.test` loads
  and all nine tabs open with no error. Its header matches the list row. The campaign link opens CMP-2026-0001. Tamil
  at 375 px: no sideways scroll, no touch target under 44 px.
- Fixed while checking: the Summary counted links, not sites (said 16, now 11 distinct sites, "and 8 more"). Each case
  line now shows its address, because one complaint can name both the URL and the domain. The picture's labels were
  piled up in the middle; each reason now sits under the site name, strong reasons first, cut to 30 letters (full
  text in the table). Three standalone links now have 44 px targets on phones. UI after the fixes: 197 tests pass.

## 5 Not done / not verified

- (Solved 22 Dec by the repair.) The dev database still has the draft campaign tables from before
  migration 0020 was rewritten:
  - `app.campaign_member` has `site` and no `indicator_id`;
  - `app.edge` and `cfg.edge_type` are missing.
  So `GET /websites/{id}` fails there. The Links tab and the `thadam.campaign_tick` worker task fail on every run too.
  This was already so before Stage 5; the Campaigns screen is affected as well. The tests run on the real 0020 and
  pass.
- The design's `/campaigns/{id}` address is `/campaigns?id=` instead, so the existing Campaigns screen stays as it is.
  Its own graph is unchanged; the new picture is on the profile.
- Sightings have no snippet or text position (B5 said "span"). Officers see the text on the complaint page.
- "Saved views" are kept per browser, not per account.
- Officer marks from Stage 4 still do not change the lists here: a rejected identifier still counts in Identifiers.
  This is the same open question as Stage 4.

## 6 Assumptions

- A website = one registrable domain (PSL), with all its URL and domain addresses. A record stays per address, so
  decisions, maker ≠ checker and notices are unchanged.
- The list's lead address is the one with the highest shown level, so the meter shows the worst address of the site.
- Low with too little coverage is shown as "not scored" (the same rule as the triage queue). A failed visit is never
  "safe".
- Auditors may read all of Stage 5, like the case view and Campaigns. Admin may not (C19).
- The Summary uses the rules' own reason text, not model text, so it needs no AI label.

## 7 Questions

1. ~~May I repair the dev database's campaign tables?~~ Approved and done 22 Dec. The repair would:
   - drop the draft tables `app.campaign`, `app.campaign_member`, `app.campaign_event` and `app.campaign_apart`
     (a draft-only table that is not in 0020);
   - re-create `app.campaign`, `app.campaign_member`, `app.campaign_event`, `app.campaign_override`, `app.edge` and
     `cfg.edge_type` from migration 0020's own SQL (like the 0021 repair on 21 Dec);
   - re-create the empty `app.reemergence_lead` from 0022, because it points at `app.campaign`;
   - let `campaign_tick` rebuild the links and campaigns from the stored evidence.
   It **deletes 2 SYNTHETIC campaigns, their 6 members and 5 campaign events** (`campaign_apart` and
   `reemergence_lead` are empty). Rebuilt campaigns may get other codes. No other table is touched. Afterwards I
   would check the profile and the Links tab in the browser.
2. Should saved views be stored per account on the server? That would need a small table. For now they are kept in
   the browser.
3. The lab's SYNTHETIC complaints reuse payment IDs and contacts across sites, so one campaign has 16 websites. That is
   F22 working as built on this data. Should the lab generator use fewer shared IDs, so the demo shows smaller rings?
