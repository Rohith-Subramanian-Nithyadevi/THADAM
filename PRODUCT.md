# Product

<!-- impeccable:product-schema 1 -->

Written 17 Dec 2026 from the repository's own documents (CLAUDE.md, docs/MASTER_PROMPT.md, docs/DECISIONS.md, FEATURES.md) and the owner's redesign brief of the same day. No separate interview was held; facts marked (inferred) come from those documents, not from a conversation.

## Platform

web

## Users
- Analysts and Reviewers of the Tamil Nadu Police Cyber Crime Wing, at a desk on an office computer (1366x768 is the stated minimum screen), reading complaints from the national portal and deciding about the websites named in them.
- Auditors, who read the audit log and verify evidence bundles; Admins, who manage users, rule settings and blacklist sources (Admins never see evidence files).
- Phones (360-430 px) must work for reading and signing in (owner brief, 17 Dec); the main work is done on desktop (inferred).

## Product Purpose
A local, human-gated workbench that turns cyber-fraud complaints into checked website cases: it extracts identifiers, visits the website in an isolated lab, looks up the domain, scores red flags with fixed rules, suggests a website and fraud type with a local model, and prepares evidence bundles and draft notices that an officer decides and a second officer approves. Success: an officer reaches a sound, documented decision faster, and every step can be shown to a court or a jury.

## Positioning
Everything runs on one machine; no cloud service, no cloud model. The model never sets the score or the final label; maker and checker are different people, enforced in the database. Failed lookups show Unknown, never safe.

## Operating Context
Government office, daylight and fluorescent light, long sessions; Tamil and English both in daily use; officers export CSV/XLSX and DOCX/PDF for files and courts. Hackathon demo on 29 Jan 2027 in Chennai (third-party listing; to confirm).

## Capabilities and Constraints
- Screens: sign in (password + authenticator code), Intake, Triage queue, Case view, Campaigns, Monitoring, Notices, Verify a bundle, System health, Rules, Audit log, Users, Blacklists.
- English/Tamil switch on every screen; keyboard use; text contrast at least 4.5:1.
- Red, amber and green only for risk and status, always with words.
- No gradients, glow, emoji, chat bubbles or decorative illustration (project rule, and owner brief 17 Dec).
- Government formats not in the problem statement are labelled PLACEHOLDER - NOT THE OFFICIAL SCHEMA on screen.
- All data during development is SYNTHETIC and labelled; the LAB MODE strip must stay visible in lab mode.
- Fonts are bundled locally (Noto Sans, Noto Sans Tamil); nothing is fetched from the internet at run time.

## Brand Commitments
- Name THADAM; line "Cyber Patrol Workbench · Tamil Nadu Police, Cyber Crime Wing".
- Plain words, a government-office voice, no marketing language.
- Owner brief 17 Dec (binding): clean, minimal, institutional; cool-slate canvas, white cards with 1px borders and restrained shadows, deep navy primary; standard modern sans, no ornate serifs or display faces; no purple/blue neon gradients, glassmorphism, glowing buttons, decorative icons or illustrations. This replaces DECISIONS D13's sand palette and serif titles.

## Evidence on Hand
- SYNTHETIC lab data only (scam lab, test fixtures). No real complainant data may be used or shown.
- No logo file beyond the wordmark; no photographs. Do not invent figures, badges or endorsements.

## Product Principles
1. The officer decides; the tool shows its reasons and its unknowns.
2. Nothing leaves the machine.
3. Every number says whether it is measured, derived or estimated.
4. Familiar controls over novelty: the tool disappears into the task.

## Accessibility & Inclusion
WCAG 2.1 AA contrast (4.5:1 body text), full keyboard use with visible focus, 44 px touch targets on touch screens, Tamil text at the same size and weight as English.
