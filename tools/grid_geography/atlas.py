"""Make a self-contained preview, V4 terrain imports, or a cross-region window."""

import argparse
import base64
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

if __package__:
    from .tiles import COVERAGE, digest, read_window, write
else:
    from tiles import COVERAGE, digest, read_window, write

HERE = Path(__file__).parent
REGIONS = {
    "BJ": ("110000", "北京", "北京"),
    "HE": ("130000", "河北", "石家庄"),
    "LN": ("210000", "辽宁", "沈阳"),
    "NX": ("640000", "宁夏", "银川"),
    "SC": ("510000", "四川", "成都"),
    "AH": ("340000", "安徽", "合肥"),
    "JX": ("360000", "江西", "南昌"),
    "ZJ": ("330000", "浙江", "杭州"),
}


def footprint(points, margin=0.25):
    """Include vertices of all routes and stations, independent of admin membership."""
    coordinates = list(points)
    if not coordinates or not math.isfinite(margin) or margin <= 0:
        raise ValueError("Need coordinates and a positive margin")
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in coordinates):
        raise ValueError("Invalid coordinate")
    xs, ys = zip(*coordinates)
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def encode_image(im):
    buffer = io.BytesIO()
    im.save(buffer, "JPEG", quality=89, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def shaded(z, scale, lat):
    """Hypsometric tint and hillshade. First row is north."""
    dy, dx = np.gradient(
        z, 110574 / scale, 111320 * math.cos(math.radians(lat)) / scale
    )
    sun = np.clip((dx + dy) * 2.5, -0.56, 0.65)
    levels = [-7000, -1000, -20, -1, 0, 80, 300, 900, 1800, 3200, 5000, 7500]
    colors = np.array(
        [
            [3, 12, 26],
            [5, 24, 43],
            [11, 42, 61],
            [12, 43, 62],
            [19, 78, 87],
            [24, 90, 96],
            [37, 113, 116],
            [60, 132, 137],
            [84, 143, 158],
            [108, 148, 178],
            [149, 177, 192],
            [224, 233, 229],
        ]
    )
    channels = [
        np.clip(np.interp(z, levels, c) * (1 + sun), 0, 255).astype("uint8")
        for c in colors.T
    ]
    return Image.fromarray(np.stack(channels, axis=-1))


def render(root, index, bounds, arcsec, geometry=None, cities=()):
    z, photo, extent = read_window(root, bounds, arcsec, index)
    west, south, east, north = extent
    lon0, lat0 = (west + east) / 2, (south + north) / 2
    kx, ky = 111.32 * math.cos(math.radians(lat0)), 110.574

    def xy(lon, lat):
        return [round((lon - lon0) * kx, 4), round((lat - lat0) * ky, 4)]

    rings = []
    if geometry is not None:
        for poly in getattr(geometry, "geoms", [geometry]):
            for ring in [poly.exterior, *poly.interiors]:
                rings.append([xy(*p) for p in ring.coords])
    labels = [dict(name=name, x=xy(x, y)[0], y=xy(x, y)[1]) for name, x, y in cities]
    size = photo.size
    factor = min(1, 1800 / max(size))
    texture_size = tuple(max(2, round(k * factor)) for k in size)
    photo = photo.resize(texture_size, Image.Resampling.LANCZOS)
    small = Image.fromarray(z.astype(np.float32)).resize(
        texture_size, Image.Resampling.BILINEAR
    )
    relief = shaded(np.asarray(small), texture_size[1] / (north - south), lat0)
    dims = [max(2, round(k * min(1, 540 / max(size)))) for k in size]
    grid = np.asarray(small.resize(dims, Image.Resampling.BILINEAR))
    height = np.rint(np.maximum(grid[::-1], 0)).astype("<u2")
    terrain = dict(
        lon0=lon0,
        lat0=lat0,
        kx=kx,
        ky=ky,
        xmin=(west - lon0) * kx,
        xmax=(east - lon0) * kx,
        ymin=(south - lat0) * ky,
        ymax=(north - lat0) * ky,
        nx=dims[0],
        ny=dims[1],
        z_exag=8,
        hm_b64=base64.b64encode(height.tobytes()).decode(),
        basemap=encode_image(photo),
        province=rings,
        city_labels=labels,
        city_rings=[],
    )
    return terrain, encode_image(relief), extent


def regions(source):
    import shapefile
    from shapely.geometry import Point, shape

    pins = json.loads((HERE / "sources.json").read_text())

    def layer(name):
        path = source / f"ne_10m_{name}.zip"
        if digest(path) != pins[path.name]["sha256"]:
            raise ValueError("Unverified vectors")
        return shapefile.Reader(str(path))

    cities = []
    with layer("populated_places") as reader:
        for row in reader.iterShapeRecords(fields=["ADM0_A3", "NAME_ZH", "POP_MAX"]):
            if row.record.ADM0_A3 == "CHN" and row.record.NAME_ZH:
                cities.append(
                    (row.record.POP_MAX, row.record.NAME_ZH, *row.shape.points[0])
                )
    shapes = {}
    with layer("admin_1_states_provinces") as reader:
        for row in reader.iterShapeRecords(fields=["iso_3166_2"]):
            iso = row.record.iso_3166_2
            if iso.startswith("CN-") and iso[3:] in REGIONS:
                shapes[iso[3:]] = shape(row.shape)
    for iso, (code, name, capital) in REGIONS.items():
        geom = shapes[iso]
        if not geom.is_valid:
            raise ValueError(name)
        ordered = sorted(cities, key=lambda p: (p[1] == capital, p[0]), reverse=True)
        labels = [
            (city, x, y) for _, city, x, y in ordered if geom.contains(Point(x, y))
        ]
        if not labels or labels[0][0] != capital:
            raise ValueError(f"Missing navigation point {capital}")
        w, s, e, n = geom.bounds
        yield (
            code,
            name,
            footprint([(w, s), (e, n)], max(0.25, 0.08 * max(e - w, n - s))),
            geom,
            labels,
        )


def build(root, source, out):
    out.mkdir(exist_ok=True, parents=True)
    index = json.loads((root / "index.json").read_text())
    views = []
    for code, name, bounds, geom, labels in [
        ("CN", "全国", COVERAGE, None, []),
        *regions(source),
    ]:
        arcsec = 60 if code == "CN" else 15
        terrain, relief, box = render(root, index, bounds, arcsec, geom, labels)
        folder = out / code
        folder.mkdir(exist_ok=True)
        write(folder / "terrain.json", terrain)
        (folder / "relief.jpg").write_bytes(base64.b64decode(relief.split(",")[1]))
        meta = dict(
            code=code,
            name=name,
            bbox=box,
            source_arcsec=arcsec,
            anchor=labels[0] if labels else None,
            terrain_sha256=digest(folder / "terrain.json"),
            relief_sha256=digest(folder / "relief.jpg"),
        )
        views.append(dict(**meta, terrain=terrain, relief=relief))
    write(
        out / "manifest.json",
        dict(
            crs="EPSG:4326",
            national_index_sha256=digest(root / "index.json"),
            areas=[
                {k: v for k, v in view.items() if k not in ("terrain", "relief")}
                for view in views
            ],
        ),
    )
    template = (HERE / "viewer.html").read_text(encoding="utf-8")
    data = json.dumps(
        views, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", "\\u003c")
    (out / "index.html").write_text(
        template.replace("__VIEWS__", data), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source", type=Path)
    mode.add_argument(
        "--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH")
    )
    parser.add_argument("--arcsec", type=int, choices=[15, 60], default=15)
    args = parser.parse_args()
    if args.source:
        build(args.root, args.source, args.out)
    else:
        idx = json.loads((args.root / "index.json").read_text())
        terrain, _, _ = render(args.root, idx, args.bbox, args.arcsec)
        write(args.out, terrain)
