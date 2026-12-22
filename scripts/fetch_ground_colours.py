"""Save a true-colour satellite picture of the ground around each glacier, for the website's 3D view.

The 3D view (web/static/glacier3d.js) lays this picture over the mountain, so the rock, scree, moraines and grass
show their real colours. It comes from ESA's Copernicus Sentinel-2 satellites (10 m true-colour image, free and open,
credit: "Contains modified Copernicus Sentinel data"), found through the free Earth Search catalogue on AWS. No
login is needed.

    python scripts/fetch_ground_colours.py                 # every glacier whose maps are on this computer
    python scripts/fetch_ground_colours.py --glacier yala --years 2021 2024

It takes up to SCENES clear autumn pictures (October and November, after the monsoon and before most winter snow)
from several years, hides cloud, cloud shadow and snow in each with the satellite's own scene classification (SCL)
plus a brightness test, and keeps the per-pixel median: so a spot snowy in one picture shows its ground from another,
and shadows that differ between dates are softened (the 3D view draws its own light). Spots never seen bare, and the
glacier itself, are filled with the colour of the nearest bare ground. The model adds its own ice and snow on top, so
where the glacier melts in the 3D view you see rock rather than a photo of old ice.

Writes web/static/ground/<glacier>.jpg (one picture of the whole model grid) and web/static/ground/index.json.
Commit both: they are small, and the licence allows sharing them with the credit shown in the 3D view.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from scipy import ndimage  # noqa: E402

STAC = "https://earth-search.aws.element84.com/v1/search"
OUT = Path(__file__).resolve().parents[1] / "web" / "static" / "ground"
PIXELS_PER_CELL_MIN = 8  # picture pixels per model cell: at least 8, and the full 10 m detail where cells are larger
MAX_SIDE = 2048  # picture pixels on the long side
SCENES = 12  # most pictures in the median
MONTHS = ("10-01", "11-30")  # after the monsoon clouds, before most winter snow
UNCOVERED_DARKER = 0.15  # share darker, inside the glacier outline
HIDE_SCL = (0, 1, 3, 8, 9, 10, 11)  # no data, saturated, cloud shadow, cloud (medium, high), thin cirrus, snow


def snowy(rgb: np.ndarray) -> np.ndarray:
    """Bright, colourless pixels: snow, ice and cloud in a true-colour picture. ``rgb`` is (3, H, W) uint8.

    Needed besides the satellite's own snow class (SCL 11): on Yala's autumn scenes SCL calls many saturated white
    pixels "not vegetated" (their 95th-percentile brightness is 230-250), and this test catches them. On Rikha
    Samba, whose rock is darker, it marks about 1 % of SCL's rock pixels (checked Dec 2026, four 2020 scenes)."""
    f = rgb.astype(float)
    bright = f.mean(axis=0)
    grey = f.max(axis=0) - f.min(axis=0)
    return (bright > 165) & (grey < 45)


def push_pull(img: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Fill the unknown pixels of ``img`` (bands, H, W) smoothly from the known ones: average the known colours over
    ever coarser 2 x 2 blocks ("push"), then come back down, using each pixel's own colour where it is known and the
    coarser average where it is not ("pull"). Gaps get a soft blend of the ground all around them, instead of
    copying single neighbours (which leaves sharp-edged tiles)."""
    from scipy.ndimage import zoom

    c, w = img.astype(float) * known, known.astype(float)
    levels = []
    while min(w.shape) > 1:
        levels.append((c, w))
        if w.shape[0] % 2 or w.shape[1] % 2:  # pad to even sizes with "unknown"
            pad = ((0, w.shape[0] % 2), (0, w.shape[1] % 2))
            c, w = np.pad(c, ((0, 0),) + pad), np.pad(w, pad)
        h, wd = w.shape[0] // 2, w.shape[1] // 2
        c = c.reshape(c.shape[0], h, 2, wd, 2).mean(axis=(2, 4))
        w = w.reshape(h, 2, wd, 2).mean(axis=(1, 3))
    est = c / np.maximum(w, 1e-9)
    for c, w in reversed(levels):
        up = zoom(est, (1, 2, 2), order=1, mode="nearest")[:, : w.shape[0], : w.shape[1]]  # coarse level x 2
        mine = c / np.maximum(w, 1e-9)
        est = np.where(w[None] > 0, mine * w[None] + up * (1 - w[None]), up)
    return est


def borrowed_grain(rgb: np.ndarray, known: np.ndarray, size: int = 32, seed: int = 1, sigma: float = 1.5,
                   strength: float = 0.6) -> np.ndarray | None:
    """The finest texture (picture minus a copy blurred by ``sigma`` pixels: rubble and boulders, not ridges, whose
    shadows would form scales when patches are turned and mixed) of randomly chosen fully bare patches of the
    picture, blended over the whole picture with overlapping soft windows and scaled by ``strength``, so filled spots
    get the grain of real rock instead of a flat colour. For looks only: it adds no colour of its own (mean zero).
    None if there is no bare patch that big."""
    f = rgb.astype(float)
    detail = strength * (f - np.stack([ndimage.gaussian_filter(b, sigma) for b in f]))
    ok = ndimage.minimum_filter(known.astype(np.uint8), size=size)[size // 2: -(size // 2) or None, size // 2: -(size // 2) or None]
    ys, xs = np.nonzero(ok)  # top-left corners of fully bare patches
    if not len(ys):
        return None
    rng = np.random.default_rng(seed)
    step = size // 2
    win = np.sin(np.pi * (np.arange(size) + 0.5) / size) ** 2  # sin^2 windows at half overlap sum to 1
    win2 = win[:, None] * win[None, :]
    h, w = known.shape
    out = np.zeros((3, h + 2 * size, w + 2 * size))  # room for the half-off-picture patches at both edges
    for y0 in range(-step, h, step):
        for x0 in range(-step, w, step):
            i = rng.integers(len(ys))
            patch = detail[:, ys[i]: ys[i] + size, xs[i]: xs[i] + size] * win2
            out[:, y0 + step: y0 + step + size, x0 + step: x0 + step + size] += patch
    return out[:, step: step + h, step: step + w]


def bare_ground(rgb: np.ndarray, remove: np.ndarray, grow: int = 2) -> np.ndarray:
    """Fill the pixels in ``remove`` (grown by ``grow`` pixels, so no bright rims stay) smoothly from the bare ground
    around them (``push_pull``), give the filled spots the grain of real rock (``borrowed_grain``), and blend with
    a soft seam."""
    remove = ndimage.binary_dilation(remove, iterations=grow) if grow else remove.copy()
    if remove.all():
        raise ValueError("the whole picture is snow, ice or cloud; try other years")
    if not remove.any():
        return rgb.copy()
    filled = push_pull(rgb, ~remove)
    grain = borrowed_grain(rgb, ~remove)
    if grain is not None:
        filled = filled + grain
    keep = ndimage.gaussian_filter((~remove).astype(float), 1.5) * ~remove  # soft seam, only inside kept pixels
    out = keep[None] * rgb + (1 - keep[None]) * filled
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def covers(feature: dict, bbox: tuple[float, float, float, float], n: int = 21) -> float:
    """Share of the box (lon/lat) inside the scene's data footprint, tested on an n x n grid of points.

    Sentinel-2 tiles overlap, and a glacier near a tile edge (Rikha Samba, at 83.5 E) is only partly inside some
    of them: the rest of the picture would be empty."""
    geom = feature.get("geometry")
    if not geom:
        return 1.0
    rings = [geom["coordinates"][0]] if geom["type"] == "Polygon" else [poly[0] for poly in geom["coordinates"]]
    px, py = np.meshgrid(np.linspace(bbox[0], bbox[2], n), np.linspace(bbox[1], bbox[3], n))
    hit = np.zeros(px.shape, dtype=bool)
    for ring in rings:  # even-odd ray casting
        r = np.asarray(ring, dtype=float)[:, :2]
        x0, y0, x1, y1 = r[:, 0], r[:, 1], np.roll(r[:, 0], -1), np.roll(r[:, 1], -1)
        inside = np.zeros(px.shape, dtype=bool)
        for a, b, c, d in zip(x0, y0, x1, y1):
            if b != d:
                inside ^= ((b > py) != (d > py)) & (px < (c - a) * (py - b) / (d - b) + a)
        hit |= inside
    return float(hit.mean())


def choose(features: list[dict], bbox: tuple[float, float, float, float], n: int = SCENES) -> list[dict]:
    """Up to ``n`` pictures for the median: one per date (the tile covering most of the box), at least half of the
    box covered, most expected bare ground first (share of the box covered x share of the scene clear of cloud and
    snow; the catalogue's cloud and snow figures are for the whole 110 km tile)."""
    best: dict[str, tuple[float, dict]] = {}
    for f in features:
        c = covers(f, bbox)
        day = f["properties"]["datetime"][:10]
        if c >= 0.5 and (day not in best or c > best[day][0]):
            best[day] = (c, f)
    def bare(cf: tuple[float, dict]) -> float:
        c, f = cf
        return c * max(0.0, 100 - f["properties"].get("eo:cloud_cover", 100) - f["properties"].get("s2:snow_ice_percentage", 100))
    ranked = [f for _, f in sorted(best.values(), key=bare, reverse=True)]
    return sorted(ranked[:n], key=lambda f: f["properties"]["datetime"])


def search(bbox: tuple[float, float, float, float], year: int, max_cloud: float) -> list[dict]:
    body = {"collections": ["sentinel-2-l2a"], "bbox": list(bbox), "limit": 100,
            "datetime": f"{year}-{MONTHS[0]}T00:00:00Z/{year}-{MONTHS[1]}T23:59:59Z",
            "query": {"eo:cloud_cover": {"lt": max_cloud}}}
    req = urllib.request.Request(STAC, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["features"]


def fetch(slug: str, years: range, max_cloud: float) -> dict:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    from rasterio.warp import transform_bounds

    from himsim.glacier.sites import prepare_site
    from web.core import glacier

    g = glacier(slug)
    data = prepare_site(g.site, g.dx)
    grid = data.grid
    left, top = grid.xmin, grid.ymax
    right, bottom = left + grid.nx * grid.dx, top - grid.ny * grid.dx
    bbox = transform_bounds(grid.crs, "EPSG:4326", left, bottom, right, top)
    scenes = choose([f for y in years for f in search(bbox, y, max_cloud)], bbox)
    if not scenes:
        raise SystemExit(f"No clear Sentinel-2 picture of {g.name} found for those years. Try other --years.")

    k = max(1, min(MAX_SIDE // max(grid.nx, grid.ny), max(PIXELS_PER_CELL_MIN, round(grid.dx / 10))))
    width, height = grid.nx * k, grid.ny * k
    transform = rasterio.transform.from_bounds(left, bottom, right, top, width, height)

    def read(href: str, bands: list[int], resampling) -> np.ndarray:
        with rasterio.open(href) as src, WarpedVRT(src, crs=grid.crs, transform=transform, width=width,
                                                   height=height, resampling=resampling) as vrt:
            return vrt.read(bands)

    stack = []
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        for scene in scenes:
            rgb = read(scene["assets"]["visual"]["href"], [1, 2, 3], Resampling.bilinear)
            scl = read(scene["assets"]["scl"]["href"], [1], Resampling.nearest)[0]
            hide = np.isin(scl, HIDE_SCL) | (rgb == 0).all(axis=0) | snowy(rgb)
            hide = ndimage.binary_dilation(hide, iterations=2)  # no bright or dark rims
            layer = rgb.astype(np.float32)
            layer[:, hide] = np.nan
            stack.append(layer)
            print(f"  {scene['id']} ({scene['properties']['datetime'][:10]}): {100 * (1 - hide.mean()):.0f} % bare ground")
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # pixels never seen bare: filled below
            median = np.nanmedian(np.stack(stack), axis=0)
    never = np.isnan(median).any(axis=0)
    ice = np.kron(data.mask.astype(np.uint8), np.ones((k, k), dtype=np.uint8)).astype(bool)  # the glacier outline
    composite = np.nan_to_num(median, nan=0).round().astype(np.uint8)
    clean = bare_ground(composite, never | ice)
    # Ground the glacier uncovers is drawn a little darker than the sunlit slopes around it (for looks only), so in
    # the 3D view students can tell rock from the model's pale ice where the ice has melted away.
    under = ndimage.gaussian_filter(ice.astype(float), k / 2)
    clean = np.clip(np.round(clean * (1 - UNCOVERED_DARKER * under)), 0, 255).astype(np.uint8)
    dates = [s["properties"]["datetime"][:10] for s in scenes]
    print(f"{g.name}: median of {len(scenes)} pictures {dates[0]} .. {dates[-1]}; "
          f"{100 * never[~ice].mean():.1f} % of the ground off the glacier never seen bare (filled)")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{slug}.jpg"
    with rasterio.open(path, "w", driver="JPEG", width=width, height=height, count=3, dtype="uint8", QUALITY=88) as dst:
        dst.write(clean)
    for aux in OUT.glob(f"{slug}.jpg.aux.xml"):
        aux.unlink()
    span = dates[0][:4] if dates[0][:4] == dates[-1][:4] else f"{dates[0][:4]}-{dates[-1][:4]}"
    return {"image": path.name, "scenes": [s["id"] for s in scenes], "dates": dates, "pixels_per_cell": k,
            "filled_share": round(float(never[~ice].mean()), 4),
            "credit": f"Ground: Copernicus Sentinel-2, {len(scenes)} autumn pictures {span}"}


def main() -> None:
    from web.core import GLACIERS, glacier_available

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--glacier", choices=sorted(GLACIERS), action="append", help="default: every available one")
    parser.add_argument("--years", type=int, nargs=2, default=(2019, 2024), metavar=("FIRST", "LAST"))
    parser.add_argument("--max-cloud", type=float, default=15.0, help="per cent cloud in the whole scene")
    args = parser.parse_args()
    slugs = args.glacier or [s for s in GLACIERS if glacier_available(s)]
    index_path = OUT / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    for slug in slugs:
        index[slug] = fetch(slug, range(args.years[0], args.years[1] + 1), args.max_cloud)
        OUT.mkdir(parents=True, exist_ok=True)  # save after each glacier, so one failure keeps the others
        index_path.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {', '.join(slugs)} in {OUT}. Commit web/static/ground/ to show them on the website.")


if __name__ == "__main__":
    main()
