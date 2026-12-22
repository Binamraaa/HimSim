"""Save a true-colour satellite picture of the ground around each glacier, for the website's 3D view.

The 3D view (web/static/glacier3d.js) lays this picture over the mountain, so the rock, scree, moraines and grass
show their real colours. It comes from ESA's Copernicus Sentinel-2 satellites (10 m true-colour image, free and open,
credit: "Contains modified Copernicus Sentinel data"), found through the free Earth Search catalogue on AWS. No
login is needed.

    python scripts/fetch_ground_colours.py                 # every glacier whose maps are on this computer
    python scripts/fetch_ground_colours.py --glacier yala --year 2023

It picks the clearest late-autumn picture (October to December: little cloud, least seasonal snow) and then removes
snow, ice and cloud from it, filling those spots with the colour of the nearest bare ground. The model adds its own
ice and snow on top, so where the glacier melts in the 3D view you see rock rather than a photo of old ice.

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
PIXELS_PER_CELL_MAX = 8  # picture pixels per model cell (a 150 m cell at 10 m imagery is 15; 8 is plenty on screen)
MAX_SIDE = 2048  # picture pixels on the long side


def snowy(rgb: np.ndarray) -> np.ndarray:
    """Bright, colourless pixels: snow, ice and cloud in a true-colour picture. ``rgb`` is (3, H, W) uint8."""
    f = rgb.astype(float)
    bright = f.mean(axis=0)
    grey = f.max(axis=0) - f.min(axis=0)
    return (bright > 165) & (grey < 45)


def bare_ground(rgb: np.ndarray, remove: np.ndarray, grow: int = 2) -> np.ndarray:
    """Fill the pixels in ``remove`` (grown by ``grow`` pixels, so no bright rims stay) with the colour of the
    nearest pixel that is kept, then soften the filled patches so they don't look streaky."""
    remove = ndimage.binary_dilation(remove, iterations=grow) if grow else remove.copy()
    if remove.all():
        raise ValueError("the whole picture is snow, ice or cloud; try another year")
    if not remove.any():
        return rgb.copy()
    idx = ndimage.distance_transform_edt(remove, return_distances=False, return_indices=True)
    filled = rgb[:, idx[0], idx[1]].astype(float)
    soft = np.stack([ndimage.uniform_filter(b, size=9) for b in filled])
    out = np.where(remove[None], soft, rgb.astype(float))
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def pick(features: list[dict]) -> dict:
    """The clearest scene: least cloud, then least snow and ice."""
    if not features:
        raise SystemExit("No clear Sentinel-2 picture found for those dates. Try another --year.")
    return min(features, key=lambda f: (round(f["properties"].get("eo:cloud_cover", 100) / 2),
                                        f["properties"].get("s2:snow_ice_percentage", 100)))


def search(bbox: tuple[float, float, float, float], year: int, max_cloud: float) -> list[dict]:
    body = {"collections": ["sentinel-2-l2a"], "bbox": list(bbox), "limit": 100,
            "datetime": f"{year}-10-01T00:00:00Z/{year}-12-31T23:59:59Z",
            "query": {"eo:cloud_cover": {"lt": max_cloud}}}
    req = urllib.request.Request(STAC, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["features"]


def fetch(slug: str, year: int, max_cloud: float) -> dict:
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
    scene = pick(search(bbox, year, max_cloud))
    p = scene["properties"]
    print(f"{g.name}: {scene['id']} ({p['datetime'][:10]}, cloud {p.get('eo:cloud_cover', '?')} %)")

    k = max(1, min(PIXELS_PER_CELL_MAX, MAX_SIDE // max(grid.nx, grid.ny)))
    width, height = grid.nx * k, grid.ny * k
    transform = rasterio.transform.from_bounds(left, bottom, right, top, width, height)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(scene["assets"]["visual"]["href"]) as src, \
            WarpedVRT(src, crs=grid.crs, transform=transform, width=width, height=height,
                      resampling=Resampling.bilinear) as vrt:
        rgb = vrt.read([1, 2, 3])
    nodata = (rgb == 0).all(axis=0)
    if nodata.mean() > 0.2:
        raise SystemExit(f"The picture only covers part of {g.name}; try another --year.")
    ice = np.kron(data.mask.astype(np.uint8), np.ones((k, k), dtype=np.uint8)).astype(bool)  # the glacier outline
    clean = bare_ground(rgb, snowy(rgb) | ice | nodata)

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{slug}.jpg"
    with rasterio.open(path, "w", driver="JPEG", width=width, height=height, count=3, dtype="uint8", QUALITY=88) as dst:
        dst.write(clean)
    for aux in OUT.glob(f"{slug}.jpg.aux.xml"):
        aux.unlink()
    return {"image": path.name, "scene": scene["id"], "date": p["datetime"][:10], "pixels_per_cell": k,
            "credit": f"Ground: Copernicus Sentinel-2, {p['datetime'][:7]}"}


def main() -> None:
    from web.core import GLACIERS, glacier_available

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--glacier", choices=sorted(GLACIERS), action="append", help="default: every available one")
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--max-cloud", type=float, default=10.0, help="per cent cloud in the whole scene")
    args = parser.parse_args()
    slugs = args.glacier or [s for s in GLACIERS if glacier_available(s)]
    index_path = OUT / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    for slug in slugs:
        index[slug] = fetch(slug, args.year, args.max_cloud)
    OUT.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {', '.join(slugs)} in {OUT}. Commit web/static/ground/ to show them on the website.")


if __name__ == "__main__":
    main()
