"""Build offline geographic tiles from the public source snapshot. No network I/O."""

from pathlib import Path
import hashlib
import json
import math
import sys

import numpy as np
from PIL import Image

if __package__:
    from .grid_extent import COVERAGE, SIZE, blocks, validate_bounds
else:
    from grid_extent import COVERAGE, SIZE, blocks, validate_bounds


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf-8",
    )


def region(bounds, arcsec):
    w, s, e, n = bounds
    validate_bounds(bounds)
    if arcsec not in (15, 60):
        raise ValueError("Invalid resolution")
    scale = 3600 // arcsec
    return (
        math.floor(w * scale),
        math.floor(s * scale),
        math.ceil(e * scale),
        math.ceil(n * scale),
    )


def key(a, x, y):
    return f"{a}s/E{x:03}N{y:02}"


def read_window(root, bounds, arcsec, index):
    """Read only overlapping tiles. Pixel centres, north to south, no clamping."""
    x0, y0, x1, y1 = region(bounds, arcsec)
    scale = 3600 // arcsec
    width, height = x1 - x0, y1 - y0
    if width * height > 20_000_000:
        raise ValueError("Choose 60 arcsec or split the request into smaller windows")
    dem = np.empty((height, width), dtype=np.int16)
    image = Image.new("RGB", (width, height))
    covered = 0
    for x, y in blocks(bounds):
        stem = key(arcsec, x, y)
        left, top = x * scale, (y + SIZE) * scale
        a, b = max(left, x0), min(top, y1)
        c, d = min(left + SIZE * scale, x1), max(top - SIZE * scale, y0)
        crop = (a - left, top - b, c - left, top - d)
        covered += (c - a) * (b - d)
        for suffix in (".png", ".jpg"):
            path = root / (stem + suffix)
            if digest(path) != index["files"][stem + suffix]:
                raise ValueError(f"Digest mismatch {stem + suffix}")
            with Image.open(path) as im:
                if im.size != (SIZE * scale, SIZE * scale):
                    raise ValueError(f"Wrong raster size {stem}")
                part = im.crop(crop)
                if suffix == ".png":
                    dem[y1 - b : y1 - d, a - x0 : c - x0] = (
                        np.asarray(part, dtype=np.int32) - 32768
                    )
                else:
                    image.paste(part, (a - x0, y1 - b))
    if covered != width * height:
        raise ValueError("Incomplete mosaic")
    return dem, image, [v / scale for v in (x0, y0, x1, y1)]


def extract_dem(src, root, arcsec, west, north, span):
    import tifffile

    tag = f"N{north}E{west:03}" if west >= 0 else "N90W180"
    with tifffile.TiffFile(src / f"ETOPO_2022_v1_{arcsec}s_{tag}_surface.tif") as tif:
        page = tif.pages[0]
        if (
            page.geotiff_tags.get("GeographicTypeGeoKey") != 4326
            or tuple(page.tags[33922].value[3:5]) != (west, north)
            or not np.allclose(page.tags[33550].value[:2], arcsec / 3600)
        ):
            raise ValueError(f"Incorrect georeferencing {tag}")
        raster = page.asarray(maxworkers=2)
    scale = 3600 // arcsec
    size = SIZE * scale
    for x, y in blocks(COVERAGE):
        if not (west <= x < west + span and north - span <= y < north):
            continue
        i, j = (north - y - SIZE) * scale, (x - west) * scale
        z = raster[i : i + size, j : j + size]
        if z.shape != (size, size) or not np.all(
            np.isfinite(z) & (z >= -12000) & (z <= 9000)
        ):
            raise ValueError(f"Bad DEM {x},{y}")
        Image.fromarray((np.rint(z) + 32768).astype(np.uint16)).save(
            root / (key(arcsec, x, y) + ".png"), compress_level=2
        )


def imagery(src, root, arcsec, west, filename):
    scale = 3600 // arcsec
    # Only allow the three pinned, digest-verified NASA images at native size.
    limit = Image.MAX_IMAGE_PIXELS
    try:
        Image.MAX_IMAGE_PIXELS = 21600**2
        with Image.open(src / filename) as im:
            if im.size != (21600, 180 * 60 if arcsec == 60 else 21600):
                raise ValueError("Incorrect Blue Marble dimensions")
            for x, y in blocks(COVERAGE):
                i, j = (x - west) * scale, (90 - y - SIZE) * scale
                if not 0 <= i < im.width:
                    continue
                side = SIZE * scale
                im.crop((i, j, i + side, j + side)).save(
                    root / (key(arcsec, x, y) + ".jpg"), quality=93, subsampling=0
                )
    finally:
        Image.MAX_IMAGE_PIXELS = limit


def build(src, root):
    inputs = json.loads(Path(__file__).with_name("sources.json").read_text())
    for name, expected in inputs.items():
        if digest(src / name) != expected["sha256"]:
            raise ValueError(f"Source changed: {name}")
    for a in (60, 15):
        (root / f"{a}s").mkdir(parents=True, exist_ok=True)
    extract_dem(src, root, 60, -180, 90, 360)
    imagery(src, root, 60, -180, "world.200408.3x21600x10800.jpg")
    for west in range(60, 150, 15):
        for north in range(15, 61, 15):
            extract_dem(src, root, 15, west, north, 15)
    for name, west in (("C1", 0), ("D1", 90)):
        imagery(src, root, 15, west, f"world.200408.3x21600x21600.{name}.jpg")
    files = {
        key(a, x, y) + ext: digest(root / (key(a, x, y) + ext))
        for a in (60, 15)
        for x, y in blocks(COVERAGE)
        for ext in (".png", ".jpg")
    }
    write(
        root / "index.json",
        dict(
            schema="grid-geography/1",
            bbox=COVERAGE,
            crs="EPSG:4326",
            order="west,south,east,north",
            tile_degrees=SIZE,
            origin="southwest tile corner",
            grid="pixel centres, first row north",
            levels_arcsec=[60, 15],
            height="PNG uint16 minus 32768 metres, ETOPO 2022",
            texture="Blue Marble 2004-08 JPEG",
            files=files,
        ),
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
