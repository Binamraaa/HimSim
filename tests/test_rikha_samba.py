"""Rikha Samba Glacier: the Hidden Valley climate record, the satellite tuning target and the field checks."""

import numpy as np
import pandas as pd
import pytest

from himsim.climate import hidden_valley
from himsim.climate.record import ClimateRecord
from himsim.glacier.observations import RIKHA_SAMBA_MEASUREMENTS, RIKHA_SAMBA_TARGET, RIKHA_SAMBA_YEARLY_MASS_BALANCE

needs_record = pytest.mark.skipif(not hidden_valley.available(),
                                  reason="run scripts/fetch_hidden_valley_climate.py first (needs internet)")


def _synthetic_record():
    idx = pd.date_range("1995-01-01", "2004-12-01", freq="MS")
    p = np.where(idx.month.isin([6, 7, 8, 9]), 80.0, 10.0) * (1 + 0.05 * (idx.year - 1995))
    return ClimateRecord("synthetic", 5000.0, pd.DataFrame({"t_c": 0.0 * p, "p_mm": p}, index=idx))


def test_scaling_to_one_measured_year_keeps_pattern():
    r = _synthetic_record()
    s = r.with_precip_scaled_to_total(450.0, "1998-10-01", "1999-09-01", "test")
    assert s.data.loc["1998-10-01":"1999-09-01", "p_mm"].sum() == pytest.approx(450.0)
    ratio = s.data["p_mm"] / r.data["p_mm"]
    assert ratio.std() < 1e-12
    assert s.sources[-1] == "test"


def test_scaling_refuses_missing_months():
    r = _synthetic_record()
    r.data.loc["1999-02-01", "p_mm"] = np.nan
    with pytest.raises(ValueError):
        r.with_precip_scaled_to_total(450.0, "1998-10-01", "1999-09-01", "test")


def test_rikha_samba_field_data_have_sources():
    for m in RIKHA_SAMBA_MEASUREMENTS:
        assert m.source and m.unit
        assert m.accepted is not None or m.kind in ("area", "smb_gradient")  # their sources state no usable ±
    assert RIKHA_SAMBA_TARGET.value == -0.44 and RIKHA_SAMBA_TARGET.uncertainty == 0.14
    assert (RIKHA_SAMBA_TARGET.first_year, RIKHA_SAMBA_TARGET.end_year) == (2000, 2020)
    assert sorted(RIKHA_SAMBA_YEARLY_MASS_BALANCE) == list(range(2012, 2020))


@needs_record
def test_hidden_valley_record_matches_the_measured_year():
    r = hidden_valley.load_record()
    assert r.elevation == hidden_valley.RIKHA_SAMBA_AWS.elevation
    a, b = hidden_valley.PRECIP_REFERENCE_PERIOD
    assert r.data.loc[a:b, "p_mm"].sum() == pytest.approx(450.0)
    assert len(r.monthly_lapse) == 12
    assert r.first_year <= 1981 and r.last_year >= 2021  # covers the tuning period and the field checks
    checks = hidden_valley.precipitation_cross_checks().set_index("how")["mm_per_year"]
    assert checks.iloc[0] > 0  # the model's yearly mean; the other rows are for the reader to compare


@needs_record
def test_rikha_samba_tuned_to_satellite_mass_balance():
    """Tuning reproduces Hugonnet's 2000-2020 mass balance, and the reality check runs on the field data."""
    from himsim.glacier.history import prepare_history, site_record
    from himsim.glacier.sites import SITES, prepare_site
    from himsim.glacier.validation import MODEL_VALUES, reality_check, yearly_mass_balance

    try:
        data = prepare_site("Rikha Samba", 50.0)
    except OSError as exc:
        pytest.skip(f"open DEMs unavailable: {exc}")
    hist = prepare_history(data, site_record(SITES["Rikha Samba"]))
    assert hist.calibration_period == (2000, 2020)
    tuned = MODEL_VALUES["mass_balance"](data, hist, 2000, 2019)
    # flow moves ice between cells but the glacier-wide balance stays close to the tuning target
    assert abs(tuned - RIKHA_SAMBA_TARGET.value) < RIKHA_SAMBA_TARGET.uncertainty
    rc = reality_check(data, hist)
    assert "geodetic" not in set(rc["kind"])  # no SRTM-minus-Copernicus thinning rows
    assert len(rc) == len(RIKHA_SAMBA_MEASUREMENTS)
    assert len(yearly_mass_balance(hist, RIKHA_SAMBA_YEARLY_MASS_BALANCE)) == 8


def test_thinning_maps_load_onto_the_model_grid(tmp_path, monkeypatch):
    """The NASA/NSIDC thinning-rate GeoTIFFs (lat/lon) land on the model grid in m/yr; a total-change file is refused."""
    from types import SimpleNamespace

    rasterio = pytest.importorskip("rasterio")
    from himsim.glacier import sites
    from himsim.glacier.validation import load_thinning_maps
    from himsim.grid import Grid

    monkeypatch.setattr(sites, "DATA_ROOT", tmp_path)
    grid = Grid.from_bounds(739000.0, 3186500.0, 746500.0, 3195500.0, dx=100.0, crs="EPSG:32644")
    site = SimpleNamespace(thinning_maps=(((2000, 2016), "rikha_samba/hma_dh_2000_2016.tif"),))
    data = SimpleNamespace(site=site, grid=grid, mask=np.ones(grid.shape, dtype=bool))
    assert load_thinning_maps(data) == {}  # nothing downloaded yet

    (tmp_path / "rikha_samba").mkdir()

    def write(value):
        n, res = 400, 0.0003
        transform = rasterio.transform.from_origin(83.44, 28.78 + res * n, res, res)
        with rasterio.open(tmp_path / site.thinning_maps[0][1], "w", driver="GTiff", height=n, width=n, count=1,
                           dtype="float32", crs="EPSG:4326", transform=transform, nodata=-9999) as dst:
            dst.write(np.full((n, n), value, dtype="float32"), 1)

    write(-0.5)
    rate = load_thinning_maps(data)[(2000, 2016)]
    assert np.nanmean(rate) == pytest.approx(-0.5, abs=1e-4) and np.isfinite(rate).mean() > 0.9
    write(-8.0 * 16)  # total change over 16 years, not a rate
    with pytest.raises(ValueError):
        load_thinning_maps(data)


def test_snowlines_are_graded_in_metres_not_percent():
    ela = next(m for m in RIKHA_SAMBA_MEASUREMENTS if m.kind == "ela" and m.low is not None)  # 5724-5872 m
    assert ela.grade(5800.0) == "matches"
    assert ela.grade(5960.0) == "close"  # 88 m above the range
    assert ela.grade(5990.0) == "off"  # 118 m above it, although only 3 % of the height


def test_fitted_slope_is_exact_on_a_tilted_plane_even_at_the_edge():
    from himsim.glacier.thickness import fitted_slope

    y, x = np.mgrid[:30, :20]
    mask = np.zeros((30, 20), dtype=bool)
    mask[3:27, 8:11] = True  # a tongue three cells wide
    slope = fitted_slope(5000.0 + 0.15 * 150.0 * y + 0.05 * 150.0 * x, mask, 150.0, 200.0)
    assert slope[mask] == pytest.approx(np.hypot(0.15, 0.05), rel=1e-6)


def test_edge_aware_thickness_thins_towards_the_snout():
    """On a grid as coarse as the taper, the old estimate gives the last cell of a tongue full thickness or more."""
    from himsim.glacier.thickness import initial_thickness

    y, _ = np.mgrid[:40, :20]
    surface = 5000.0 + 0.12 * 150.0 * y
    mask = np.zeros(surface.shape, dtype=bool)
    mask[5:35, 7:12] = True
    old = initial_thickness(surface, mask, 150.0)
    new = initial_thickness(surface, mask, 150.0, edge_aware=True)
    assert old[5, 9] >= old[20, 9]
    assert new[5, 9] < 0.8 * new[20, 9]
    assert new.sum() == pytest.approx(old.sum())  # same total ice, only spread differently
