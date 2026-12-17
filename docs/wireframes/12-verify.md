# Wireframe 12 - Verify a bundle (F25)

Built without waiting for approval (owner, 16 Dec). Menu item "Verify a bundle" for Analyst, Reviewer, Auditor.

```
| Verify an evidence bundle                                                                 |
| Choose a bundle ZIP that THADAM made. Every file is hashed again and compared ...         |
| Bundle file [Choose file] bundle-12.zip   [Check this file]                               |
|                                                                                           |
| Changed: 1 problems found.                                     (red, role=alert)          |
|  - files/screenshot.png: SHA-256 does not match the manifest                              |
| manifest.json SHA-256 3f2a...                                                             |
| The file is checked and thrown away; it is not stored. Each check is written to the audit |
```

Case view, Evidence part: each bundle has links "Download" and "Certificate draft (DOCX)".
Tamper demo: download a bundle, change one byte of a file inside it (or replace the screenshot), check it here: the file is named.
