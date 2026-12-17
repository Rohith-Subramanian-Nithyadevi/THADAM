# Wireframe 14 - AI investigator box on the Case view (F28)

Built without waiting for approval (owner, 16 Dec). Under the watch box in the Domain section.

```
| AI investigator                                                                              |
| The local model looks up what THADAM already recorded ... at most 12 read-only steps ...     |
| [Ask the investigator]                         (Analyst, Reviewer; hidden while one waits)   |
| Finished · asked by analyst1 on 17 Dec, 10:00                                               |
| Notes (advice, not a finding)                                                               |
|   SYNTHETIC: two websites share one UPI ID ...                                              |
| > All 4 steps (limit 12)                        (details/summary, closed by default)         |
|   #  Step                                   Why (model)        What it read                  |
|   1  get_linked_websites(quickprofit.test)  look for links     found: true; linked: ...      |
|   2  refused: not on the read-only list delete_record                                        |
|   Model thadam-roles, prompt investigator-2026.12.17a                                        |
```
