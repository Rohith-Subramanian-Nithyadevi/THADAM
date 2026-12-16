"""Makes the three SYNTHETIC pictures the lab payment pages show (F17). Run once in the tests container; the PNG files
are kept in lab/labkit/static so the lab itself needs no picture library.

    python -m tools.build_payment_images <folder>
"""

import sys
from pathlib import Path

QR = "upi://pay?pa=temple.gifts@labupi&pn=SYNTHETIC%20Lucky%20Traders&mc=5999&tr=SYN0001&tn=order&am=499.00&cu=INR"
QR_NONAME = "upi://pay?pa=booking.desk@labupi&am=1500.00&cu=INR"
LINES = ("PAY THE CLAIM FEE", "UPI ID: prize.claim.desk@labupi", "Account name: Mohan Raj (SYNTHETIC)",
         "Account number: 60200987654312", "IFSC: LABK0004521")


def qr_png(text: str, path: Path) -> None:
    import zxingcpp
    from PIL import Image

    img = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode, ec_level="M").to_image(scale=6)
    Image.fromarray(img).save(path) if not hasattr(img, "save") else img.save(path)


def text_png(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 60 + 56 * len(LINES)), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 34)
    for i, line in enumerate(LINES):
        d.text((30, 30 + 56 * i), line, fill="black", font=font)
    img.save(path)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    qr_png(QR, out / "SYNTHETIC_upi_qr.png")
    qr_png(QR_NONAME, out / "SYNTHETIC_upi_qr_noname.png")
    text_png(out / "SYNTHETIC_payment_text.png")
    print("\n".join(f"{p.name} {p.stat().st_size} B" for p in sorted(out.glob("*.png"))))
