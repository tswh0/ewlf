#!/usr/bin/env python3
import json
import re
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
ORIGINALS_DIR = ROOT / "photos" / "originals"
THUMBS_DIR = ROOT / "photos" / "thumbs"
FULL_DIR = ROOT / "photos" / "full"
MANIFEST = ROOT / "photos.json"

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
XMP_CITY = re.compile(rb"<photoshop:City>([^<]+)</photoshop:City>")
XMP_COUNTRY = re.compile(rb"<photoshop:Country>([^<]+)</photoshop:Country>")


def extract_meta(img: Image.Image) -> tuple[str | None, str | None]:
    year = None
    location = None
    exif = img.getexif()
    exif_ifd = exif.get_ifd(0x8769) if exif else {}
    dt = exif_ifd.get(36867) or exif.get(306)
    if isinstance(dt, str) and len(dt) >= 4 and dt[:4].isdigit():
        year = dt[:4]
    desc = exif.get(270)
    if isinstance(desc, str) and desc.strip():
        location = desc.strip()
    xmp = img.info.get("xmp")
    if isinstance(xmp, bytes):
        city_m = XMP_CITY.search(xmp)
        country_m = XMP_COUNTRY.search(xmp)
        parts = [
            m.group(1).decode("utf-8", errors="ignore").strip()
            for m in (city_m, country_m)
            if m
        ]
        if parts:
            location = ", ".join(parts)
    return year, location


def avg_color(img: Image.Image) -> str:
    tiny = img.resize((1, 1), Image.Resampling.BOX)
    r, g, b = tiny.getpixel((0, 0))[:3]
    return f"#{r:02x}{g:02x}{b:02x}"


def main() -> None:
    if not ORIGINALS_DIR.exists():
        ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Drop source images into {ORIGINALS_DIR} and re-run.")
        return

    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    FULL_DIR.mkdir(parents=True, exist_ok=True)

    files = sorted(
        p for p in ORIGINALS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in EXTENSIONS
    )
    entries = []

    for src in files:
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", src.stem).strip("-") or "photo"
        with Image.open(src) as raw:
            year, location = extract_meta(raw)
            img = ImageOps.exif_transpose(raw).convert("RGB")
            w, h = img.size
            bg = avg_color(img)

            for size in (360, 720):
                sq = ImageOps.fit(img, (size, size), Image.Resampling.LANCZOS)
                sq.save(THUMBS_DIR / f"{stem}-{size}.avif", format="AVIF", quality=58, speed=6)
                sq.save(THUMBS_DIR / f"{stem}-{size}.webp", format="WEBP", quality=78, method=6)

            full_img = img.copy()
            full_img.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            full_img.save(FULL_DIR / f"{stem}.avif", format="AVIF", quality=68, speed=6)
            full_img.save(FULL_DIR / f"{stem}.webp", format="WEBP", quality=82, method=6)

            entry = {
                "id": stem,
                "width": w,
                "height": h,
                "bg": bg,
                "thumbAvif": f"photos/thumbs/{stem}-360.avif 360w, photos/thumbs/{stem}-720.avif 720w",
                "thumbWebp": f"photos/thumbs/{stem}-360.webp 360w, photos/thumbs/{stem}-720.webp 720w",
                "src": f"photos/thumbs/{stem}-720.webp",
                "fullAvif": f"photos/full/{stem}.avif",
                "full": f"photos/full/{stem}.webp",
                "alt": location or stem.replace("-", " "),
            }
            if year:
                entry["year"] = year
            if location:
                entry["location"] = location
            entries.append(entry)

    MANIFEST.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Built {len(entries)} photos into {MANIFEST}")


if __name__ == "__main__":
    main()
