# Wireframe 13 - Rule configurations (F27, part of F29 Admin)

Built without waiting for approval (owner, 16 Dec). Menu item "Rules" for Reviewer, Auditor, Admin (not Analyst).

```
| Rule configurations                                                                         |
| The red-flag rules, their weights and the level thresholds. A change is a new draft ...     |
| Weights and thresholds are PLACEHOLDER starting values (PLACEHOLDER - NOT THE OFFICIAL ...) |
| Version  State    Why                       Written by                         [Open]       |
| 1        Active   shipped seed v3           shipped with THADAM                Open         |
| 2        Draft    raise C10                 admin1                             Open         |
|                                                                                             |
| Version 2 (Draft)  [Make a draft from this](Admin) [Back-test against the active rules]     |
|                    [Turn on](Reviewer)                                                       |
| Levels: Low from 0 %  Medium from 25 %  High from 50 %  Critical from 75 %                   |
| Rule                          Weight (1-10)   Detector                                       |
| C03 Misleading claims         5               built                                          |
|                                                                                             |
| Back-test: draft 2 against active 1                                                          |
| 12 websites: 3 move up, 2 move down, 1 change level.                                         |
| Website             Now (active rules)        With this draft          Change                |
| b.test              #2 · Medium · 40 %        #1 · Critical · 80 %     up 1 · level changes  |
|                                                                                             |
| This draft cannot be turned on:                                    (red, role=alert)         |
|  - 'Block' could never be recommended: it needs the level high or critical ...               |
```
Keyboard: native buttons, inputs and tables. 1366x768: tables scroll inside their box.
