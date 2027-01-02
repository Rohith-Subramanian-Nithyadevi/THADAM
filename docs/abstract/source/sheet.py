"""Contact sheet of the PDF pages for checking by eye: python sheet.py out.png dpi first last"""
import sys, pymupdf
from PIL import Image
d = pymupdf.open(str(__import__("pathlib").Path(__file__).parent.parent / "THADAM_Abstract_Demo.pdf")); out, dpi, a, z = sys.argv[1], *map(int, sys.argv[2:])
P = [Image.frombytes("RGB", (x.width, x.height), x.samples) for x in (p.get_pixmap(dpi=dpi) for p in list(d)[a - 1:z])]
c = min(len(P), 5); w, h = P[0].size; o = Image.new("RGB", (c * (w + 8), -(-len(P) // c) * (h + 8)), "#668")
for k, x in enumerate(P): o.paste(x, (k % c * (w + 8), k // c * (h + 8)))
o.save(out); print(len(d))
