"""Turn NASA's HMA_Glacier_dH files for Rikha Samba into the two maps HimSim reads.

NASA/NSIDC *High Mountain Asia Gridded Glacier Thickness Change from Multi-Sensor DEMs* v1
(Maurer et al. 2019, doi:10.5067/GGGSQ06ZR0R8) comes as one file per glacier and period, named with the period and
the glacier's inventory number, e.g. ``..._2000_2016_...`` and ``...15.04847...`` for Rikha Samba (RGI60-15.04847).

    # A. files you downloaded yourself (NetCDF .nc or GeoTIFF .tif, any folder):
    python scripts/fetch_rikha_samba_thinning.py --folder "%USERPROFILE%\\Downloads"
    # B. or let the script download them with your NASA Earthdata login (pip install earthaccess first):
    python scripts/fetch_rikha_samba_thinning.py --download

It keeps only files that cover Rikha Samba, picks the thickness-change variable (not the uncertainty), and writes
``<HIMSIM data>/rikha_samba/hma_dh_1975_2000.tif`` and ``hma_dh_2000_2016.tif``. Nothing is uploaded anywhere,
and the files stay out of git (the data folder is git-ignored).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.merge import merge  # noqa: E402
from rasterio.warp import transform_bounds  # noqa: E402

from himsim.glacier.sites import DATA_ROOT, SITES  # noqa: E402

SITE = SITES["Rikha Samba"]
RGI_NUMBER = "04847"  # RGI60-15.04847
SHORT_NAME = "HMA_Glacier_dH"
PERIOD = re.compile(r"(19\d\d|20\d\d)[_-](19\d\d|20\d\d)")
SKIP = re.compile(r"err|sig|unc|std|count|nobs|num|time|date|mask|lat|lon|crs|x$|y$", re.I)
WANT = re.compile(r"dh|dz|thick|rate|change|elev", re.I)


def glacier_box() -> tuple[float, float, float, float]:
    """Rikha Samba's outline box in lon/lat, with a small margin."""
    import json

    with open(SITE.outline_geojson) as f:
        coords = np.array([c for feat in json.load(f)["features"]
                           for ring in feat["geometry"]["coordinates"] for c in ring])
    w, s, e, n = transform_bounds(SITE.crs, "EPSG:4326", coords[:, 0].min(), coords[:, 1].min(),
                                  coords[:, 0].max(), coords[:, 1].max())
    return w - 0.01, s - 0.01, e + 0.01, n + 0.01


def thickness_change_layer(path: Path) -> str:
    """The raster to read: for NetCDF, the thickness-change variable; for GeoTIFF, the file itself."""
    with rasterio.open(path) as src:
        subs = list(src.subdatasets)
    if not subs:
        return str(path)
    names = {s: s.rsplit(":", 1)[-1] for s in subs}
    good = [s for s, v in names.items() if WANT.search(v) and not SKIP.search(v)] or \
           [s for s, v in names.items() if not SKIP.search(v)]
    if not good:
        raise ValueError(f"{path.name}: no thickness-change variable among {sorted(names.values())}")
    print(f"  {path.name}: using variable '{names[good[0]]}' (others: {sorted(set(names.values()) - {names[good[0]]})})")
    return good[0]


def overlaps(layer: str, box) -> bool:
    with rasterio.open(layer) as src:
        w, s, e, n = transform_bounds(src.crs or "EPSG:4326", "EPSG:4326", *src.bounds)
    return not (e < box[0] or w > box[2] or n < box[1] or s > box[3])


def download(folder: Path, box) -> None:
    try:
        import earthaccess
    except ImportError:
        sys.exit("--download needs the earthaccess package:  pip install earthaccess")
    earthaccess.login()  # asks for your NASA Earthdata user name and password, or reads ~/.netrc
    results = earthaccess.search_data(short_name=SHORT_NAME, bounding_box=box)
    print(f"Earthdata: {len(results)} files cover Rikha Samba")
    earthaccess.download(results, str(folder))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", default=str(Path.home() / "Downloads" / "hma_glacier_dh"),
                        help="where the downloaded .nc/.tif files are (or go, with --download)")
    parser.add_argument("--download", action="store_true", help="download with earthaccess and your Earthdata login")
    parser.add_argument("--out", default=str(DATA_ROOT / "rikha_samba"))
    args = parser.parse_args()
    folder, out = Path(args.folder), Path(args.out)
    box = glacier_box()
    if args.download:
        folder.mkdir(parents=True, exist_ok=True)
        download(folder, box)
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".nc", ".nc4", ".tif", ".tiff"))
    print(f"Looking at {len(files)} files in {folder}")
    by_period: dict[tuple[int, int], list[tuple[bool, str]]] = {}
    for p in files:
        m = PERIOD.search(p.name)
        if not m:
            continue
        period = (int(m.group(1)), int(m.group(2)))
        layer = thickness_change_layer(p)
        if overlaps(layer, box):
            by_period.setdefault(period, []).append((RGI_NUMBER in p.name, layer))
    wanted = dict(SITE.thinning_maps)
    out.mkdir(parents=True, exist_ok=True)
    for period, name in wanted.items():
        layers = by_period.get(tuple(period), [])
        if not layers:
            print(f"{period[0]}-{period[1]}: no file covers Rikha Samba (the 1975-2000 set has ~650 of ~1,040 glaciers)")
            continue
        exact = [layer for is_rikha, layer in layers if is_rikha]
        use = exact or [layer for _, layer in layers]
        srcs = [rasterio.open(layer) for layer in use]
        mosaic, transform = merge(srcs, nodata=np.nan, dtype="float64")
        band = mosaic[0] * (srcs[0].scales[0] or 1.0) + (srcs[0].offsets[0] or 0.0)
        crs = srcs[0].crs or "EPSG:4326"
        for s in srcs:
            s.close()
        target = out / Path(name).name
        with rasterio.open(target, "w", driver="GTiff", height=band.shape[0], width=band.shape[1], count=1,
                           dtype="float32", crs=crs, transform=transform, nodata=np.nan, compress="deflate") as dst:
            dst.write(band.astype("float32"), 1)
        valid = band[np.isfinite(band)]
        print(f"{period[0]}-{period[1]}: wrote {target} from {len(use)} file(s); median {np.median(valid):+.2f}, "
              f"range {valid.min():+.1f} to {valid.max():+.1f} (should be metres per year, mostly small and negative)")


if __name__ == "__main__":
    main()
