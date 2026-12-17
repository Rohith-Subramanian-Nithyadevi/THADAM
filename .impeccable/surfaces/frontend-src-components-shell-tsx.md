---
version: 1
slug: "frontend-src-components-shell-tsx"
primary_target: "frontend/src/components/Shell.tsx"
related_targets: ["frontend/src/pages/SignIn.tsx","frontend/src/styles.css"]
---

Scope: the whole THADAM shell (header, lab strip, side navigation, footer), the sign-in card, and the shared tokens every screen uses (frontend/src/styles.css, components/Shell.tsx, pages/SignIn.tsx). Mode: Operate. Audience and job: PRODUCT.md. Constraints: keep all routes, fields, text and behaviour; EN/Tamil; 1366x768 desktop and 360-430 px phones with no page-level sideways scroll; 44 px touch targets.

## Direction contract

THESIS: A records office that is calm and exact: the officer's case and its reasons are the brightest thing on the screen. Refuses the legacy portal look (heavy colour bands, sand paper, serif headings) and the AI dashboard look (gradients, glow, glass, icon tiles).

OWN-WORLD: Cool slate canvas (#f3f5f8), white working surfaces with a 1px slate line and a low two-layer shadow, deep navy (#14284b) for the primary action, the current menu item and the wordmark; text near-black navy (#101b2d) and slate (#4a5568). Noto Sans for English and Tamil, one family, weights 400/600/700. Radii 6px controls, 10px surfaces. State colours (red, amber, green) only on risk and status chips, always with words.

STORY: The officer sees at once where they are (white top bar, menu on the left with the current item tinted navy), whether this is the lab (amber strip under the bar), works in the white panels, and reads the system's promise in the footer.

FIRST VIEWPORT: Signed out: white top bar (wordmark left, English | தமிழ் segmented switch right), amber LAB MODE strip, a centred 400px white sign-in card with clear labels, 44px fields, a password Show/Hide control and a full-width navy Continue button, help text under it; footer line at the bottom of the page. Signed in: same bar plus name, role and Sign out; 240px menu; content area.

FORM: seed: none (pinned) - "Clean, minimal, institutional elegance. Crisp off-white/cool-slate canvas, pure white surface cards with subtle 1px borders and soft, restrained shadows, and a refined deep navy primary palette." and "Standard, highly legible modern sans-serif typography".

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
