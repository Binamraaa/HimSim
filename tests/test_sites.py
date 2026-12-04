"""Site registry: open DEM sources and the Rikha Samba domain."""

import json

import numpy as np
import pytest

from himsim.dem import srtm_tile_url
from himsim.glacier.sites import SITES, load_site


def test_srtm_tile_names():
    assert srtm_tile_url(28, 83).endswith("/skadi/N28/N28E083.hgt.gz")
    assert srtm_tile_url(-1, -71).endswith("/skadi/S01/S01W071.hgt.gz")


def test_rikha_samba_domain_matches_rgi():
    """SRTM 2000 surface inside the RGI 6.0 outline reproduces the RGI area and elevations (needs internet once)."""
    site = SITES["Rikha Samba"]
    with open(site.outline_geojson) as f:
        rgi = json.load(f)["features"][0]["properties"]
    try:
        data = load_site(site, dx=50.0)
    except OSError as exc:  # first run offline: SRTM/Copernicus tiles not cached yet
        pytest.skip(f"open DEMs unavailable: {exc}")
    m = data.mask
    assert abs(m.sum() * 50.0**2 / 1e6 - rgi["area_km2"]) < 0.05 * rgi["area_km2"]
    assert abs(np.median(data.surface[m]) - rgi["zmed"]) < 30
    assert abs(data.surface[m].min() - rgi["zmin"]) < 50 and abs(data.surface[m].max() - rgi["zmax"]) < 50
    # Copernicus terrain and SRTM agree on rock to within a few metres (datums both converted to EGM2008)
    assert abs(np.median((data.observed[2000] - data.observed[2013])[~m])) < 6
    assert data.ice_domain[m].all() and np.isfinite(data.bed).all()


def test_missing_dems_say_how_to_get_them(tmp_path, monkeypatch):
    """A student who skipped the download gets the fix (the fetch script), not a raster-library traceback."""
    import himsim.glacier.sites as sites

    monkeypatch.setattr(sites, "DATA_ROOT", tmp_path)
    yala = SITES["Yala"]
    assert [p.name for p in sites.missing_dems(yala)] == list(yala.dems.values())
    assert sites.missing_dems(SITES["Rikha Samba"]) == []  # open DEMs download themselves
    with pytest.raises(FileNotFoundError, match="scripts/fetch_yala_dems.py"):
        load_site(yala)


def test_fetch_script_downloads_the_files_the_site_reads():
    """scripts/fetch_yala_dems.py must fetch exactly Yala's DEM files, with the Zenodo record the README credits."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "fetch_yala_dems.py"
    spec = importlib.util.spec_from_file_location("fetch_yala_dems", path)
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    assert sorted(fetch.FILES) == sorted(SITES["Yala"].dems.values())
    assert "zenodo.org/records/7412758/" in fetch.URL and "10.5281/zenodo.7412758" in fetch.CREDIT
