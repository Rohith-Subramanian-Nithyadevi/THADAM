# Screen 05: Blacklists (Admin)

Status: **built 16 Dec 2026** (`frontend/src/pages/BlacklistsPage.tsx`). Screenshots of the real app (SYNTHETIC lab data, 1366x768). Tamil is a DRAFT translation.

Images: `05-blacklists-en.png`, `05-blacklists-ta.png`.

- Admin only. An Analyst, Reviewer or Auditor sees the answer for a domain in the case view (Domain part), not this page.
- One line per list: entries, age of the local copy, and the status in words. "In use, but the copy is missing or out of date" is never shown as fine.
- *Load a list*: CSV with `value,category,listed_at`. It replaces the whole list; a file that cannot be read is refused with the reason and the old copy stays.
- No source on the internet is offered, because none is built (DECISIONS C34).
