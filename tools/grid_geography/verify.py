"""Check a built national tile library and the independently distributed atlas."""

import base64
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from tiles import COVERAGE, SIZE, blocks, digest, key, read_window


def require(ok, context):
    if not ok:
        raise ValueError(context)


def verify(root, out):
    index = json.loads((root / "index.json").read_text())
    catalog = json.loads((out / "manifest.json").read_text())
    require(
        catalog["national_index_sha256"] == digest(root / "index.json"),
        "Mismatched atlas and tile library",
    )
    require(
        index["bbox"] == list(COVERAGE)
        and index["crs"] == catalog["crs"] == "EPSG:4326",
        "Wrong coverage",
    )
    expected = {
        key(level, x, y) + ext
        for level in (15, 60)
        for x, y in blocks(COVERAGE)
        for ext in (".png", ".jpg")
    }
    require(set(index["files"]) == expected, "Unexpected or missing tile")
    for name in sorted(expected):
        path = root / name
        require(digest(path) == index["files"][name], name)
        side = SIZE * (240 if name.startswith("15s") else 60)
        with Image.open(path) as im:
            require(im.size == (side, side), name)
            im.load()
            if name.endswith(".png"):
                low, high = im.getextrema()
                require(20768 <= low <= high <= 41768, name)
    # A single read crosses both a source file seam and a tile seam.
    for level in (15, 60):
        z, _, _ = read_window(root, (104, 29, 106, 31), level, index)
        for i, x in enumerate((104, 105)):
            for j, y in enumerate((30, 29)):
                n = 3600 // level
                part, _, _ = read_window(root, (x, y, x + 1, y + 1), level, index)
                require(
                    np.array_equal(z[n * j : n * (j + 1), n * i : n * (i + 1)], part),
                    "Seam mismatch",
                )
    require(
        len(catalog["areas"]) == 9 and catalog["areas"][0]["code"] == "CN",
        "Incomplete scope",
    )
    html = (out / "index.html").read_text(encoding="utf-8")
    for area in catalog["areas"]:
        folder = out / area["code"]
        require(digest(folder / "terrain.json") == area["terrain_sha256"], folder)
        require(digest(folder / "relief.jpg") == area["relief_sha256"], folder)
        t = json.loads((folder / "terrain.json").read_text())
        require(
            len(base64.b64decode(t["hm_b64"], validate=True)) == t["nx"] * t["ny"] * 2,
            folder,
        )
        require(t["hm_b64"] in html and t["basemap"] in html, folder)
        with (
            Image.open(io.BytesIO(base64.b64decode(t["basemap"].split(",")[1]))) as tex,
            Image.open(folder / "relief.jpg") as relief,
        ):
            require(tex.size == relief.size, folder)
            tex.load()
            relief.load()
        if area["anchor"]:
            name, lon, lat = area["anchor"]
            pin = t["city_labels"][0]
            require(
                name == pin["name"]
                and abs((lon - t["lon0"]) * t["kx"] - pin["x"]) < 0.001
                and abs((lat - t["lat0"]) * t["ky"] - pin["y"]) < 0.001,
                folder,
            )
            require(
                all(
                    abs(x) <= t["xmax"] and abs(y) <= t["ymax"]
                    for ring in t["province"]
                    for x, y in ring
                ),
                folder,
            )
    print(
        f"Verified {len(expected)} raster files, both seam tests and {len(catalog['areas'])} views"
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
