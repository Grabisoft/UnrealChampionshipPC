"""The game's manual for the launcher's MANUAL viewer, from the player's own PDF.

    python scripts/manual.py <manual.pdf> <out folder>

The usual scans hold two booklet pages per PDF page (and the cover spread is back cover | front
cover). Each scan is taken at its own resolution, cut into its two pages, put in booklet order,
doubled in size with a Lanczos filter, sharpened, and levelled so paper is white and print black.
Writes p01.jpg, p02.jpg ... and pages.txt (their count). Nothing of the manual comes with the project.
"""
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter, ImageOps


def native_scale(page):
    """The render scale that gives the scan's own pixels (none invented, none lost)."""
    w, _ = page.get_size()
    best = 0
    for obj in page.get_objects():
        if obj.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
            px = max(obj.get_px_size())
            best = max(best, px)
    return max(1.0, best / max(page.get_size())) if best else 3.0


def enhance(img):
    img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=(0.4, 0.4), preserve_tone=True)
    return img.filter(ImageFilter.UnsharpMask(radius=2.2, percent=110, threshold=2))


def spread_halves(img):
    """Cut at the spine: the darkest column near the middle (the fold's shadow), else the middle."""
    g = img.convert("L")
    w, h = g.size
    lo, hi = int(w * 0.47), int(w * 0.53)
    band = g.crop((lo, h // 10, hi, h * 9 // 10)).resize((hi - lo, 1), Image.BOX)
    cols = list(band.get_flattened_data() if hasattr(band, 'get_flattened_data') else band.getdata())
    cut = lo + min(range(len(cols)), key=lambda i: cols[i]) if cols else w // 2
    if abs(cut - w // 2) > w * 0.02:
        cut = w // 2
    return img.crop((0, 0, cut, h)), img.crop((cut, 0, w, h))


def convert(pdf_path, out, progress=lambda done, total: None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(pdf_path))
    n = len(pdf)
    pages = []
    for i in range(n):
        page = pdf[i]
        img = page.render(scale=native_scale(page)).to_pil().convert("RGB")
        if img.width > img.height * 1.15:            # a spread: two pages
            pages.append(spread_halves(img))
        else:
            pages.append((img,))
        progress(i + 1, n * 2)
    order = []
    if len(pages[0]) == 2:                           # cover spread: back | front
        back, front = pages[0]
        order = [front] + [p for spread in pages[1:] for p in spread] + [back]
    else:
        order = [p for spread in pages for p in spread]
    for k, img in enumerate(order, 1):
        enhance(img).save(out / f"p{k:02d}.jpg", quality=92, subsampling=0)
        progress(n + k * n // len(order), n * 2)
    (out / "pages.txt").write_text(str(len(order)))
    return len(order)


if __name__ == "__main__":
    print(convert(sys.argv[1], sys.argv[2], lambda d, t: print(f"{d}/{t}", end="\r")), "pages")
