#!/usr/bin/env python3
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime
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

_geo_cache: dict[tuple[float, float], str | None] = {}
_last_geo_req = 0.0


def _dms_to_deg(dms, ref: str) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
    except (TypeError, ValueError):
        return None
    val = d + m / 60.0 + s / 3600.0
    if str(ref).upper() in ("S", "W"):
        val = -val
    return val


def extract_gps(exif: Image.Exif) -> tuple[float, float] | None:
    gps = exif.get_ifd(0x8825) if exif else {}
    if not gps:
        return None
    lat = _dms_to_deg(gps.get(2), gps.get(1, "N"))
    lon = _dms_to_deg(gps.get(4), gps.get(3, "E"))
    if lat is None or lon is None:
        return None
    return lat, lon


def reverse_geocode(lat: float, lon: float) -> str | None:
    global _last_geo_req
    key = (round(lat, 2), round(lon, 2))
    if key in _geo_cache:
        return _geo_cache[key]

    wait = 1.1 - (time.monotonic() - _last_geo_req)
    if wait > 0:
        time.sleep(wait)

    query = urllib.parse.urlencode({
        "format": "jsonv2",
        "lat": f"{lat:.5f}",
        "lon": f"{lon:.5f}",
        "zoom": "10",
        "accept-language": "en",
    })
    req = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/reverse?{query}",
        headers={"User-Agent": "ewlf-gallery-builder/1.0 (https://ewlf.de)"},
    )
    result = None
    try:
        _last_geo_req = time.monotonic()
        with urllib.request.urlopen(req, timeout=8) as resp:
            addr = json.loads(resp.read().decode("utf-8")).get("address", {})
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("village")
                or addr.get("municipality")
                or addr.get("county")
            )
            country = addr.get("country")
            parts = [p for p in (city, country) if p]
            if parts:
                result = ", ".join(parts)
    except Exception:
        result = None

    _geo_cache[key] = result
    return result


def extract_meta(img: Image.Image, fallback_ts: float) -> tuple[str | None, str | None, float]:
    year = None
    location = None
    ts = fallback_ts
    exif = img.getexif()
    exif_ifd = exif.get_ifd(0x8769) if exif else {}
    dt = exif_ifd.get(36867) or exif.get(306)
    if isinstance(dt, str) and len(dt) >= 4 and dt[:4].isdigit():
        year = dt[:4]
        try:
            ts = datetime.strptime(dt[:19], "%Y:%m:%d %H:%M:%S").timestamp()
        except ValueError:
            pass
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
    if not location:
        coords = extract_gps(exif)
        if coords:
            location = reverse_geocode(*coords)
    return year, location, ts


def avg_color(img: Image.Image) -> str:
    tiny = img.resize((1, 1), Image.Resampling.BOX)
    r, g, b = tiny.getpixel((0, 0))[:3]
    return f"#{r:02x}{g:02x}{b:02x}"


def output_files_for(stem: str, digest: str) -> list[Path]:
    tag = f"{stem}-{digest}"
    return [
        THUMBS_DIR / f"{tag}-360.avif",
        THUMBS_DIR / f"{tag}-360.webp",
        THUMBS_DIR / f"{tag}-720.avif",
        THUMBS_DIR / f"{tag}-720.webp",
        FULL_DIR / f"{tag}.avif",
        FULL_DIR / f"{tag}.webp",
    ]


def main() -> None:
    if not ORIGINALS_DIR.exists():
        ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Drop source images into {ORIGINALS_DIR} and re-run.")
        return

    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    FULL_DIR.mkdir(parents=True, exist_ok=True)

    existing: dict[tuple[str, str], dict] = {}
    if MANIFEST.exists():
        try:
            for item in json.loads(MANIFEST.read_text(encoding="utf-8")):
                if isinstance(item, dict) and item.get("id") and item.get("hash"):
                    existing[(item["id"], item["hash"])] = item
        except Exception:
            pass

    files = sorted(
        p for p in ORIGINALS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in EXTENSIONS
    )
    entries = []
    kept_files: set[Path] = set()
    built_count = 0
    cached_count = 0

    for src in files:
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", src.stem).strip("-") or "photo"
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:8]
        tag = f"{stem}-{digest}"
        outs = output_files_for(stem, digest)
        cached = existing.get((stem, digest))

        if cached and all(p.exists() for p in outs):
            kept_files.update(outs)
            entries.append((float(cached.get("ts", 0.0)), stem, cached))
            cached_count += 1
            continue

        with Image.open(src) as raw:
            year, location, ts = extract_meta(raw, src.stat().st_mtime)
            img = ImageOps.exif_transpose(raw).convert("RGB")
            w, h = img.size
            bg = avg_color(img)

            for size in (360, 720):
                sq = ImageOps.fit(img, (size, size), Image.Resampling.LANCZOS)
                sq.save(THUMBS_DIR / f"{tag}-{size}.avif", format="AVIF", quality=58, speed=6)
                sq.save(THUMBS_DIR / f"{tag}-{size}.webp", format="WEBP", quality=78, method=6)

            full_img = img.copy()
            full_img.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            full_img.save(FULL_DIR / f"{tag}.avif", format="AVIF", quality=68, speed=6)
            full_img.save(FULL_DIR / f"{tag}.webp", format="WEBP", quality=82, method=6)

            entry = {
                "id": stem,
                "hash": digest,
                "ts": ts,
                "width": w,
                "height": h,
                "bg": bg,
                "thumbAvif": f"photos/thumbs/{tag}-360.avif 360w, photos/thumbs/{tag}-720.avif 720w",
                "thumbWebp": f"photos/thumbs/{tag}-360.webp 360w, photos/thumbs/{tag}-720.webp 720w",
                "src": f"photos/thumbs/{tag}-720.webp",
                "fullAvif": f"photos/full/{tag}.avif",
                "full": f"photos/full/{tag}.webp",
                "alt": location or stem.replace("-", " "),
            }
            if year:
                entry["year"] = year
            if location:
                entry["location"] = location
            kept_files.update(outs)
            entries.append((ts, stem, entry))
            built_count += 1

    removed = 0
    for folder in (THUMBS_DIR, FULL_DIR):
        for stale in folder.iterdir():
            if stale.is_file() and stale not in kept_files:
                stale.unlink()
                removed += 1

    entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
    ordered = [item[2] for item in entries]
    MANIFEST.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Manifest updated: {built_count} built, {cached_count} cached, {removed} stale removed ({len(ordered)} total).")


if __name__ == "__main__":
    main()
