# Complaints: choose an Excel file first (31 Dec 2026)

**Status:** approved by the owner in chat, 31 Dec 2026 (card layout from the owner's sample picture).

## Why
The officer using THADAM is a police officer or constable without technical training. The one long list of every complaint,
narrowed by a file dropdown, was hard to understand. The page must show at first sight what to open and what is left to do.

## Goals
- `/complaints` shows one card per Excel file, newest first, with "All complaints" always the first card.
- A card says: file name, date, number of complaints, and the one thing that matters now (left to decide, waiting, finished, or a problem).
- `/complaints?file=<id>` is the table of one file; `/complaints?file=all` is the same table for every file, with the file named in a column.
- Search by file name; 12 files at a time, then *Show more*.
- The file list on the upload page goes: files are in one place.

## Non-goals
The page of one complaint, the Dashboard and the government exports do not change. No dark theme: the deck colours stay.

## Rules
- Old links without `file` but with a filter (`?show=`, `?find=`, `?high=`, `?offset=`) open the table of all complaints.
- A complaint in two files counts in each file, and once in *All complaints*.
- A file that is still being read, or that failed, never says "All finished".
- An Auditor sees the cards and tables, read only, without upload or file repair.
- The table names only the website with the highest risk and "+n more"; "not enough data" is never shown as safe.
- Status buttons with no complaints are hidden, except the one in use.

## Approaches
1. Rows in a table: quicker to scan with very many files, but looks like more data. Not chosen.
2. **Cards (chosen by the owner):** clearer for a first-time user; search and *Show more* cover many files.

## Server
`GET /api/v1/complaint-files?find=&limit=&batch_id=` (Analyst, Reviewer, Auditor). Counts come from the same query as the
complaints list, so a card and the table it opens always agree. No migration.
