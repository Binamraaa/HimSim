"""Glacier sites: where the data lives and how to turn it into a model domain.

Adding a new glacier = adding a ``GlacierSite`` entry to ``SITES``.

Data root defaults to ``<repo>/DEM_and_ortho/DEM_and_ortho`` and can be
overridden with the ``HIMSIM_DATA`` environment variable.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import label

from himsim.dem import geoid_undulation, read_copernicus, read_srtm
from himsim.grid import Grid, coverage_on_grid, fill_gaps, read_on_grid
from himsim.store import cached
from himsim.glacier.observations import (RIKHA_SAMBA_MEASUREMENTS, RIKHA_SAMBA_TARGET, RIKHA_SAMBA_YEARLY_MASS_BALANCE,
                                         YALA_MEASUREMENTS, YALA_YEARLY_MASS_BALANCE, MassBalanceTarget, Measurement)
from himsim.glacier.thickness import initial_thickness

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("HIMSIM_DATA", REPO_ROOT / "DEM_and_ortho" / "DEM_and_ortho"))
OUTLINE_DIR = Path(__file__).resolve().parent / "outlines"  # small GeoJSONs, versioned with the code
# Open global DEMs a site can name instead of a local file (downloaded on first use, heights above EGM2008).
OPEN_DEM_READERS = {"srtm": read_srtm, "copernicus": read_copernicus}


@dataclass(frozen=True)
class GlacierSite:
    name: str
    description: str
    bounds: tuple[float, float, float, float]  # xmin, ymin, xmax, ymax in ``crs``
    dems: dict[int, str]  # year -> DEM filename in DATA_ROOT, or an open DEM key from ``OPEN_DEM_READERS``
    start_year: int  # the DEM whose surface is the initial ice surface
    terrain_years: tuple[int, ...]  # DEMs (in priority order) used for ice-free terrain around the glacier
    crs: str = "EPSG:32645"
    outline_geojson: str | None = None  # glacier outline (Polygon in ``crs``); falls back to the start DEM footprint
    vertical_datum: str = "geoid"  # of the local DEM files: "geoid" (above sea level) or "ellipsoid" (converted)
    geoid_fallback: float | None = None  # EGM2008 undulation (m) to use if the PROJ geoid grid is unavailable
    measurements: tuple[Measurement, ...] = ()  # independent field data for the reality check
    yearly_mass_balance: tuple[tuple[int, tuple[float, float]], ...] = ()  # (year, (m w.e., ±)) from stakes
    climate: str = "kyanjin"  # reference climate record, a key of ``history.CLIMATE_RECORDS``
    # Tuning: by default the mean thinning between the start DEM and the last DEM. A site whose DEMs can't be
    # differenced reliably names a satellite mass balance instead and sets ``dem_changes_usable`` to False.
    calibration_target: MassBalanceTarget | None = None
    dem_changes_usable: bool = True
    # How the starting ice thickness treats cells at the glacier's edge (``thickness.fitted_slope``). On for coarse
    # grids. Yala (50 m) keeps the older estimate: it is the one checked against the 1982-2009 thickness measurements.
    edge_aware_thickness: bool = False
    # Satellite thinning-rate maps (m of surface change per year), (first, last) year -> file in DATA_ROOT.
    # Checked by ``validation.thinning_map_checks`` when the files are present; never redistributed.
    thinning_maps: tuple[tuple[tuple[int, int], str], ...] = ()

    def path(self, year: int) -> Path:
        return DATA_ROOT / self.dems[year]

    def grid(self, dx: float) -> Grid:
        return Grid.from_bounds(*self.bounds, dx=dx, crs=self.crs)

    def is_open(self, year: int) -> bool:
        return self.dems[year] in OPEN_DEM_READERS


YALA = GlacierSite(
    name="Yala",
    description="Yala Glacier, Langtang valley, Rasuwa district (~28.23 N, 85.62 E). ICIMOD benchmark glacier.",
    bounds=(361500.0, 3121500.0, 366500.0, 3126500.0),
    # Survey DEMs: Sunako, Fujita, Izumi, Yamaguchi, Sakai & Kayastha (2023), "Up-glacier propagation of surface
    # lowering of Yala Glacier", J. Glaciol. 69(274), 425-432, doi:10.1017/jog.2022.118; files unchanged from their
    # dataset, Zenodo doi:10.5281/zenodo.7412758 (CC BY 4.0: credit required). Per the dataset description:
    # 1981 = 10 m, from a map made by ground photogrammetry in 1981 (Yokoyama 1984; Fujita and Nuimura);
    # 2007 = 2 m, from 14 oblique photographs taken with handheld cameras from a private jet (the weakest of the
    # three); 2015 = 1 m, from 519 UAV photographs. The file names carry the authors' co-registration shifts.
    dems={
        1981: "1981Yala_dem_20_-10_bias_cor.tif",
        2007: "2007Yala_dem_0_-4_bias_cor.tif",
        2015: "2015Yala_dem_0_0_bias_cor.tif",
    },
    start_year=1981,
    terrain_years=(2007, 2015),
    # RGI60-15.03954, outline from Nov 2000 (2.107 km2). The 1981 DEM footprint is ~4.1 km2
    # because it also covers a neighbouring glacier and stable ground below the terminus.
    outline_geojson=str(OUTLINE_DIR / "yala_rgi60.geojson"),
    # Inferred, not documented by the DEM producer: on ice-free terrain all three DEMs sit 30.0-31.5 m
    # below Copernicus GLO-30 (EGM2008 heights), matching the EGM2008 undulation here (-31.4 m).
    vertical_datum="ellipsoid",
    geoid_fallback=-31.4,
    measurements=YALA_MEASUREMENTS,
    yearly_mass_balance=tuple(YALA_YEARLY_MASS_BALANCE.items()),
)

RIKHA_SAMBA = GlacierSite(
    name="Rikha Samba",
    description="Rikha Samba Glacier, Hidden Valley, Mustang district (~28.82 N, 83.49 E). ICIMOD benchmark glacier.",
    # >= 1.9 km beyond the outline on every side (outline x 740962-744599, y 3188454-3193519).
    bounds=(739000.0, 3186500.0, 746500.0, 3195500.0),
    # No survey DEMs: the start surface is SRTM (Shuttle radar, 11-22 Feb 2000), the epoch of the RGI outline
    # (29 Sep 2001) and of the Hugonnet et al. (2021) 2000-2020 mass balance. Copernicus GLO-30 (TanDEM-X,
    # acquired 2011-2015, no per-cell dates) gives the terrain; 2013 is only the middle of that window.
    dems={2000: "srtm", 2013: "copernicus"},
    start_year=2000,
    terrain_years=(2013,),
    crs="EPSG:32644",
    outline_geojson=str(OUTLINE_DIR / "rikha_samba_rgi60.geojson"),  # RGI60-15.04847, 6.504 km2
    measurements=RIKHA_SAMBA_MEASUREMENTS,
    yearly_mass_balance=tuple(RIKHA_SAMBA_YEARLY_MASS_BALANCE.items()),
    climate="hidden_valley",
    # SRTM (radar, penetrates snow by metres) minus Copernicus (2011-2015, no per-cell dates) gives no reliable
    # thinning rate here, so the model is tuned to the satellite mass balance of Hugonnet et al. (2021).
    calibration_target=RIKHA_SAMBA_TARGET,
    dem_changes_usable=False,
    edge_aware_thickness=True,  # 150 m cells: without it the snout starts over 100 m thick and a hole opens above it
    # NASA/NSIDC HMA_Glacier_dH v1 (Maurer et al. 2019, doi:10.5067/GGGSQ06ZR0R8), KH-9 Hexagon and ASTER, 30 m.
    # Free with a NASA Earthdata account; download steps in docs/rikha_samba.md. Saved under these names.
    thinning_maps=(((1975, 2000), "rikha_samba/hma_dh_1975_2000.tif"),
                   ((2000, 2016), "rikha_samba/hma_dh_2000_2016.tif")),
)

SITES: dict[str, GlacierSite] = {YALA.name: YALA, RIKHA_SAMBA.name: RIKHA_SAMBA}


@dataclass
class SiteData:
    site: GlacierSite
    grid: Grid
    surface: np.ndarray  # initial surface (ice where glaciated, terrain elsewhere)
    bed: np.ndarray
    thickness: np.ndarray  # initial ice thickness
    mask: np.ndarray  # initial glacier extent
    ice_domain: np.ndarray  # where ice may exist: the glacier plus the connected valley below its snout
    observed: dict[int, np.ndarray]  # observed surfaces by year, m above the EGM2008 geoid (NaN outside coverage)
    notes: list[str]  # how the domain was built, for display


ADVANCE_MARGIN_M = 50.0  # ice may advance onto connected terrain up to this far above the initial snout


def ice_domain_mask(surface: np.ndarray, mask: np.ndarray, margin: float = ADVANCE_MARGIN_M) -> np.ndarray:
    """The glacier plus the terrain it could advance onto: lower than its snout (+margin) and connected to it.

    This keeps the model glacier inside its own basin. Without it, ice at the top of the
    glacier spills over the surrounding ridge crests into neighbouring valleys.
    """
    snout = surface[mask].min()
    candidate = mask | (surface < snout + margin)
    labels, _ = label(candidate)
    return np.isin(labels, np.unique(labels[mask]))


def _outline_mask(site: GlacierSite, grid: Grid) -> np.ndarray:
    with open(site.outline_geojson) as f:
        gj = json.load(f)
    geoms = [feat["geometry"] for feat in gj["features"]] if gj.get("type") == "FeatureCollection" else [gj]
    from rasterio.features import rasterize

    return rasterize(geoms, out_shape=grid.shape, transform=grid.transform, fill=0, default_value=1).astype(bool)


def missing_dems(site: GlacierSite) -> list[Path]:
    """The site's local DEM files that aren't on disk (open DEMs are downloaded on demand, so never missing)."""
    return [site.path(year) for year in site.dems if not site.is_open(year) and not site.path(year).is_file()]


def missing_dems_message(site: GlacierSite, missing: list[Path]) -> str:
    """What to tell a student who hasn't downloaded the elevation maps yet."""
    how = ("Download them (about 24 MB) with:\n    python scripts/fetch_yala_dems.py" if site.name == "Yala"
           else "See the README (Run it yourself) for where to get them.")
    return (f"{site.name}'s elevation maps (DEMs) are missing: {', '.join(p.name for p in missing)}\n"
            f"  Looked in: {missing[0].parent}\n  {how}\n"
            "  If you already have them somewhere else, set HIMSIM_DATA to that folder.")


def load_site(site: GlacierSite, dx: float = 50.0, thickness_method: str = "scaled",
              use_copernicus: bool = True) -> SiteData:
    """Build the model domain: glacier mask, surface, ice thickness and bed.

    All heights are converted to metres above the EGM2008 geoid (≈ sea level), the datum
    of weather stations and Copernicus. The off-glacier terrain comes from the
    ``terrain_years`` DEMs, which are assumed stable outside the glacier. Remaining holes
    are filled from Copernicus GLO-30 (or interpolated when offline). The glacier mask is
    the outline if given, otherwise the ``start_year`` DEM footprint.
    Bed = surface - estimated thickness.
    """
    grid = site.grid(dx)
    notes = []
    files = [year for year in site.dems if not site.is_open(year)]
    missing = missing_dems(site)
    if missing:
        raise FileNotFoundError(missing_dems_message(site, missing))
    observed = {year: read_on_grid(site.path(year), grid) for year in files}
    if files and site.vertical_datum == "ellipsoid":
        n = geoid_undulation(grid, site.geoid_fallback)
        observed = {year: z - n for year, z in observed.items()}
        notes.append(f"Site DEMs converted from WGS84 ellipsoid to EGM2008 heights (geoid {n.mean():+.1f} m).")
    for year in site.dems:
        if site.is_open(year):  # already above EGM2008
            observed[year] = OPEN_DEM_READERS[site.dems[year]](grid)
            notes.append(f"{year} surface: open DEM '{site.dems[year]}'.")
    observed = dict(sorted(observed.items()))

    if site.outline_geojson:
        mask = _outline_mask(site, grid)
        notes.append(f"Glacier outline: {Path(site.outline_geojson).stem}.")
    elif site.is_open(site.start_year):
        raise ValueError(f"{site.name}: a site starting from an open DEM needs an outline")
    else:
        mask = coverage_on_grid(site.path(site.start_year), grid) >= 0.5
        notes.append(f"Glacier outline: footprint of the {site.start_year} DEM.")
    mask &= np.isfinite(observed[site.start_year])

    terrain = np.full(grid.shape, np.nan)
    for year in site.terrain_years:
        terrain = np.where(np.isfinite(terrain), terrain, observed[year])
    holes = ~np.isfinite(terrain)
    if holes.any() and use_copernicus:
        try:
            terrain = np.where(holes, read_copernicus(grid), terrain)
            notes.append(f"{holes.mean():.0%} of the terrain filled from Copernicus GLO-30.")
        except Exception as exc:  # offline: fall back to interpolation
            notes.append(f"Copernicus unavailable ({type(exc).__name__}); terrain gaps interpolated.")
    terrain = fill_gaps(terrain)

    surface = np.where(mask, observed[site.start_year], terrain)
    thickness = initial_thickness(surface, mask, dx, thickness_method, edge_aware=site.edge_aware_thickness)
    return SiteData(site=site, grid=grid, surface=surface, bed=surface - thickness, thickness=thickness,
                    mask=mask, ice_domain=ice_domain_mask(surface, mask), observed=observed, notes=notes)


def prepare_site(name: str, dx: float = 50.0) -> SiteData:
    """``load_site`` with a disk cache: the raw DEMs are only read the first time.

    The cache is keyed on the code, not on the DEM files: delete ``data/cache`` after replacing DEMs.
    """
    return cached("site", (name, float(dx)), lambda: load_site(SITES[name], dx=dx))
