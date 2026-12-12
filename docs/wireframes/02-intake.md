# Wireframe 02: Intake (upload and file list, column matching, one file's rows)

Status: **approved by the owner on 12 Dec 2026, and built** (frontend `pages/IntakePage.tsx`; menu item *Intake* for Analyst and Reviewer). Checked by 26 UI tests and in the browser at 1366x768 (12 Dec, English and Tamil, SYNTHETIC files).

Differences between the images and the built screens:
- File status while saving reads "Working: *x* of *n* rows" (rows checked so far, from `pending_count`); *Saved* and *Set aside* show "–" until the file is done, because those counts are final only then.
- "Done: *n* rows not saved" counts rows set aside **and** rows with a database error (the image said "set aside").
- The file box is the browser's own file picker (keyboard and screen-reader friendly) instead of a drawn button.
- The limits line comes from the server (`GET /batches` returns `limits`), so it always shows the current setting; the SYNTHETIC-only sentence appears only while the real-data gate is on.
- The column-matching and one-file views have a *Back to Intake* link. All three views live at `/intake`; reloading the page returns to the file list.
- The file name is sent percent-encoded (a browser cannot put Tamil letters in a request header); the server decodes it.
- Found in the browser check and changed: the complaint-text panel stays in view (sticky) while the rows scroll, and opening it no longer scrolls the list back to the top. A file whose column layout has been saved, but that has not been sent again, shows "Column layout saved: send the file again" with no button (the server reports `layout_known`). Changing a column choice clears the old error message.

Images (1366x768, built with `src/build02.py`, same fonts and colours as wireframes 00 and 01, DECISIONS D13):

| Screen | English | Tamil (DRAFT translation, to be checked by a Tamil-speaking officer) |
|---|---|---|
| Intake: upload and recent files (just after an upload) | `02-intake-en.png` | `02-intake-ta.png` |
| Match the columns (file with a new column layout) | `02-mapping-en.png` | `02-mapping-ta.png` |
| One file: rows and complaint text | `02-batch-en.png` | `02-batch-ta.png` |

Every file name, number, acknowledgement number and complaint in the images is a SYNTHETIC example.

Fit at 1366x768 (MEASURED in headless Chrome, `data-fit` in each page):

| Page | English | Tamil |
|---|---|---|
| Intake | fits | 42 px of scrolling (the wireframe note at the bottom) |
| Match the columns | 85 px of scrolling | 103 px of scrolling |
| One file | fits | 11 px of scrolling |

The column list scrolls because a file can have any number of columns (the placeholder layout has 25). That is why the name and the *Save* button sit **above** the list. Nothing scrolls sideways.

Contrast: the one new colour pair, the blue "in progress" badge (`#1E3A6E` on `#E6ECF5`), is 9.38:1 (MEASURED). All other pairs come from wireframe 00 (lowest 6.65:1).

## Who sees it

*Intake* appears in the menu for **Analyst and Reviewer** only. The server allows only those two roles on every intake call. Admin and Auditor do not see the menu item; if they call the API anyway, they get 403.

## Behaviour

**Intake.**
- *Choose file…* opens the computer's file picker (CSV or Excel `.xlsx`). *Upload* sends the file.
- The limits are shown under the box: 50 MB and 200,000 rows. Until the real-data gate is cleared, only SYNTHETIC test files are accepted.
- After an upload, one message line appears:
  - New file: "*N* rows received. They are being saved in the background…"
  - The same file again: "This file was already received on *date*. Nothing new was saved." The existing row in the list is highlighted.
  - New column layout: the screen moves straight to *Match the columns*.
  - Refused file: one plain sentence for each reason the server gives:

    | Server reason | Message |
    |---|---|
    | `file_too_large` | Larger than 50 MB. |
    | `too_many_rows` | More than 200,000 rows. |
    | `file_type` | Not a CSV or .xlsx file. Old .xls files are not accepted: save the file as .xlsx. |
    | `encoding` | The CSV is not UTF-8: save it again as "CSV UTF-8". |
    | `empty` | No header row. |
    | `no_rows` | A header row, but no rows. |
    | `header_duplicate` | Two columns have the same name. |
    | `header_blank` | A column has no name. |
    | `csv_malformed` | The CSV structure is broken. |
    | `unpacked_too_large` | The Excel file unpacks to more than 300 MB. |
    | `not_synthetic` | Real complaint data is not accepted yet (real-data gate). |

- **Recent files** (newest 50) shows the file name with who sent it and when, then *Rows*, *Saved* and *Set aside*, then a status. Each status has text, never only a colour:

  | Status text | Badge | Meaning |
  |---|---|---|
  | Waiting | blue | Queued, not started. |
  | Saving: *x* of *n* | blue | Live, from `pending_count`. |
  | Needs column matching | blue | New column layout. |
  | Done | green | Every row saved. |
  | Done: *n* rows set aside | neutral | Some rows were quarantined. |
  | Stopped after 3 tries | red | `last_error` is shown on the file's page. |

- While any file is *Waiting* or *Saving*, the list refreshes itself every 5 seconds, and stops when none are left.
- *Open* goes to the file's page. *Match columns* goes to the matching screen.

**Match the columns.**
- The screen shows each column name from the file, with a list of the THADAM fields. The field list is labelled PLACEHOLDER - NOT THE OFFICIAL SCHEMA, and *(not used)* is allowed.
- A column whose name matches a field (ignoring case) is pre-selected; every other column starts as *(not used)*.
- The three personal fields are marked "kept only as a fingerprint".
- *Save and process the file* checks four things, in the same order as the server:
  - each column is listed once;
  - only known fields are used;
  - no field is used twice;
  - Acknowledgement_No is chosen.

  A problem is shown next to the column it concerns.
- THADAM did **not** keep the file (owner decision 1). After saving, the page sends the same file again by itself, and it joins the same entry in the list. If the officer closed the page, they choose the file again on *Intake*; the layout is now known, so it goes straight through.
- A layout is saved for good. Editing or deleting a layout is **not built**.

**One file.**
- The page shows the file name, when and by whom it was received, the start of its fingerprint, and the column layout used.
- Four counts: *Rows*, *Saved*, *Set aside*, *Errors*.
- Tabs show *All rows*, *Set aside* or *Errors*, 100 rows per page.
- Each row shows its row number in the file, the acknowledgement number and the masked complainant mobile (`******0101`). A row that was set aside also shows its reason. The reason names the column, never the cell's value.
- Rows that were set aside are not saved. The file is not kept, so they cannot be retried from THADAM: they are corrected in NCRP and arrive in a later daily file. A *Retry* button would not work, so there is none.
- *Show text* opens the complaint text on the right:
  - The warning that the text may still contain other people's personal data is always on top.
  - The complainant's own name, mobile and e-mail appear as tokens such as `[COMPLAINANT_MOBILE]`.
  - Below the text: how many replacements were made, and the guessed language.
  - Each opening is written to the audit log (`narrative.view`), and the page says so.
  - The text is not kept in the browser (`Cache-Control: no-store`). *Close* clears it from the page.
- If the file stopped (red status), a box at the top shows the reason the server recorded ("Stopped after 3 attempts: …"). There is no *Restart* button; restarting a stopped file is not built.

## Keyboard
- Tab order follows reading order, and every control is a real button, link or field.
- The column lists are real `<select>` elements.
- *Show text* moves focus to the text panel. *Close* returns focus to the row's link.
