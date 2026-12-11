"""WCAG 2.x contrast for every text/background pair used in wireframe 00."""
def lum(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
PAIRS = [
    ("Header title / navy band", "#FFFFFF", "#1B2B4B"),
    ("Header subtitle / navy band", "#D5DCE8", "#1B2B4B"),
    ("Selected language / white", "#1B2B4B", "#FFFFFF"),
    ("Lab banner text", "#4A3300", "#FCEFC9"),
    ("Body text / page", "#221D16", "#FBF8F2"),
    ("Body text / white box", "#221D16", "#FFFFFF"),
    ("Muted text / page", "#5B5145", "#FBF8F2"),
    ("Muted text / menu sand", "#5B5145", "#F4EEE3"),
    ("Muted text / white box", "#5B5145", "#FFFFFF"),
    ("Menu text / menu sand", "#221D16", "#F4EEE3"),
    ("Current menu item / sand-2", "#1B2B4B", "#E9E0D0"),
    ("Page title navy / page", "#1B2B4B", "#FBF8F2"),
    ("Panel title navy / white", "#1B2B4B", "#FFFFFF"),
    ("Link / page", "#1E3A6E", "#FBF8F2"),
    ("Link / white box", "#1E3A6E", "#FFFFFF"),
    ("Table header / sand", "#221D16", "#F4EEE3"),
    ("Footer text / sand", "#5B5145", "#F4EEE3"),
    ("Button text / navy", "#FFFFFF", "#1B2B4B"),
    ("Working badge", "#1D5A33", "#E3F1E7"),
    ("Not working badge", "#9B2219", "#FBE6E3"),
    ("Could not check badge", "#4F473C", "#ECE6DB"),
]
worst = min(ratio(f, b) for _, f, b in PAIRS)
for name, f, b in PAIRS:
    r = ratio(f, b)
    print(f"{r:5.2f}:1  {'PASS' if r >= 4.5 else 'FAIL'}  {name}  ({f} on {b})")
print(f"lowest {worst:.2f}:1; all >= 4.5: {worst >= 4.5}")
