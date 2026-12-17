# Wireframe 11 - Monitoring and alerts (F23)

Built without waiting for approval (owner, 16 Dec). Plain government look (D13). 1366x768. Menu item "Monitoring" for Analyst, Reviewer, Auditor.

```
+--------------------------------------------------------------------------------------------+
| THADAM   Intake  Triage queue  Campaigns  Monitoring  System health          [EN|TA] Sign out
+--------------------------------------------------------------------------------------------+
| Monitoring and alerts                                                                        |
| Watched websites are visited and looked up again on a schedule. A change raises an alert.   |
|                                                                                              |
| Watched websites                                                                             |
| Website                    How often      Last check        Next check       Open  Actions   |
| festival-deals-shop.test   [Every day v]  17 Dec 10:02      18 Dec 09:31      2     Check now  Stop watching
|                                                                                              |
| Alerts   Show [Open v]   Download CSV · Download Excel                                       |
| Alert levels are THADAM starting values (PLACEHOLDER - NOT THE OFFICIAL SCHEMA). Unknown is  |
| never reported as a change.                                                                  |
| When           Website                 Change                       Before         After      State
| 17 Dec 10:02   festival-deals-shop.test Payment identifier change    upi_vpa:a@..   upi_vpa:b@..  [note____] [Acknowledge]
|                                         [High]                                                |
+--------------------------------------------------------------------------------------------+
```

Case view, Domain part: a box "Monitoring": "This website is not watched." How often [Every day v] [Start watching] (Analyst, Reviewer), or "Watched (Every day). Next check: ...".

Auditor: reads both tables and downloads; no Check now, Stop, Acknowledge or Start watching.
Keyboard: every control is a native select, button, link or input; Tab order follows the table rows.
