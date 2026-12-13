import sys
import pymupdf

doc = pymupdf.open(sys.argv[1])
for n in [int(x) for x in sys.argv[2:]]:      # 1-based PDF pages
    page = doc[n - 1]
    h = page.rect.height
    print(f"\n=== pdf page {n} | label={page.get_label()!r} ===")
    for b in page.get_text("blocks"):
        x0, y0, x1, y1, text = b[:5]
        zone = "TOP" if y1 < h * 0.12 else "BOTTOM" if y0 > h * 0.88 else None
        if zone:
            print(f"{zone:6} y={y0:6.1f} | {text.strip()!r}")