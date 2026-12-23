"""Comparing the model with reality: observed DEMs and independent field measurements.

Differencing two DEMs gives the *geodetic* thinning rate. ``history.calibrate`` uses
it to tune the climate, and ``band_comparison`` checks *where* the model thins compared
with where the glacier really thinned, elevation band by elevation band. Calibrating on
the glacier-wide average and checking the pattern is a meaningful test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from himsim.climate.record import ClimateRecord
from himsim.constants import RHO_ICE, RHO_WATER
from himsim.glacier.model import ICE_THRESHOLD_M
from himsim.glacier.observations import Measurement
from himsim.glacier.sites import SiteData
from himsim.glacier.smb import annual_smb, equilibrium_line_altitude, glacier_wide_smb


def geodetic_rate(data: SiteData, year_a: int, year_b: int) -> float:
    """Mean surface-elevation change rate (m/yr) over the initial glacier where both DEMs have data."""
    a, b = data.observed[year_a], data.observed[year_b]
    valid = data.mask & np.isfinite(a) & np.isfinite(b)
    return float(np.mean(b[valid] - a[valid]) / (year_b - year_a))


def band_comparison(data: SiteData, modeled_surface: np.ndarray, year: int, band_m: float = 100.0) -> pd.DataFrame:
    """Observed vs modelled elevation change since ``start_year``, by start-surface elevation band."""
    start_surface = data.observed[data.site.start_year]
    obs = data.observed[year]
    valid = data.mask & np.isfinite(obs) & np.isfinite(start_surface)
    z = start_surface[valid]
    edges = np.arange(np.floor(z.min() / band_m) * band_m, z.max() + band_m, band_m)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = valid & (start_surface >= lo) & (start_surface < hi)
        if sel.sum() < 3:
            continue
        rows.append({
            "band": f"{lo:.0f}-{hi:.0f}",
            "z_mid": 0.5 * (lo + hi),
            "cells": int(sel.sum()),
            "observed_dh": float(np.mean(obs[sel] - start_surface[sel])),
            "modeled_dh": float(np.mean(modeled_surface[sel] - start_surface[sel])),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- independent field measurements

def _by_year(hist) -> dict[int, np.ndarray]:
    start = hist.result.scenario.start_year
    return {int(round(y)) + start: s for y, s in zip(hist.result.snapshot_years, hist.result.snapshots)}


def _year_rows(hist, first: int, last: int) -> np.ndarray:
    """Indices of the yearly diagnostics for calendar years ``first``..``last``."""
    cal = np.round(hist.result.years).astype(int) + hist.result.scenario.start_year
    return np.nonzero((cal >= first) & (cal <= last))[0]


def _centre_thickness(data, hist, year, z_low, z_high):
    """Thickness along the glacier's centre line in an elevation band (by start-year surface).

    Radar profiles follow the centre line, where the ice is thickest, so the model
    equivalent is the thickest quarter of its ice cells in that band (75th percentile).
    """
    h = _by_year(hist)[year]
    z0 = data.observed[data.site.start_year]
    sel = data.mask & (z0 >= z_low) & (z0 <= z_high) & (h > ICE_THRESHOLD_M)
    return float(np.percentile(h[sel], 75)) if sel.any() else 0.0


def _smb_gradient(data, hist, first, last):
    """Mean d(SMB)/dz at the ELA over the years, in m w.e. per 100 m."""
    res, start = hist.result, hist.result.scenario.start_year
    out = []
    for year in range(first, last + 1):
        td, pf = res.scenario.temp_delta(year - start), res.scenario.precip_factor(year - start)
        ela = equilibrium_line_altitude(res.climate, td, pf)
        b = annual_smb(np.array([ela - 50.0, ela + 50.0]), res.climate, td, pf)
        out.append((b[1] - b[0]) * RHO_ICE / RHO_WATER)
    return float(np.mean(out))


def _smb_gradient_band(data, hist, first, last, z_low, z_high):
    """Mean rise of the mass balance with height between two heights, over the years, in m w.e. per 100 m."""
    res, start = hist.result, hist.result.scenario.start_year
    out = []
    for year in range(first, last + 1):
        td, pf = res.scenario.temp_delta(year - start), res.scenario.precip_factor(year - start)
        b = annual_smb(np.array([z_low, z_high]), res.climate, td, pf)
        out.append((b[1] - b[0]) * RHO_ICE / RHO_WATER * 100.0 / (z_high - z_low))
    return float(np.mean(out))


MODEL_VALUES = {
    "volume": lambda d, h, year: float(_by_year(h)[year].sum() * d.grid.cell_area / 1e9),
    "area": lambda d, h, year: float((_by_year(h)[year] > ICE_THRESHOLD_M).sum() * d.grid.cell_area / 1e6),
    "centre_thickness": _centre_thickness,
    "max_thickness": lambda d, h, year: float(_by_year(h)[year].max()),
    "mass_balance": lambda d, h, first, last: float(
        h.result.smb_glacier[_year_rows(h, first, last)].mean() * RHO_ICE / RHO_WATER),
    "ela": lambda d, h, first, last: float(np.mean(h.result.ela[_year_rows(h, first, last)])),
    "smb_gradient": _smb_gradient,
    "smb_gradient_band": _smb_gradient_band,
}


def _fmt(v: float) -> str:
    """Readable number: no scientific notation, sensible decimals for the magnitude."""
    a = abs(v)
    return f"{v:,.0f}" if a >= 100 else f"{v:.1f}" if a >= 10 else f"{v:.2f}" if a >= 0.1 else f"{v:.3f}"


def reality_check(data: SiteData, hist) -> pd.DataFrame:
    """The model against every measurement: DEM thinning rates plus the site's field data.

    The thinning rate over the calibration period is excluded (it was used to tune the model). Sites
    whose DEMs can't be differenced (``GlacierSite.dem_changes_usable``) have no thinning rows.
    """
    rows = []
    cal = f"{hist.calibration_period[0]}-{hist.calibration_period[1]}"
    for r in hist.rates.itertuples():
        if r.period == cal:
            continue
        m = Measurement(f"How fast did the surface drop, {r.period.replace('-', '–')}?", "geodetic",
                        round(r.observed_m_per_yr, 2), "m/yr",
                        "Sunako et al. (2023), Journal of Glaciology 69(274), doi:10.1017/jog.2022.118: survey DEMs "
                        "(Zenodo doi:10.5281/zenodo.7412758, CC BY 4.0); rate computed by HimSim")
        rows.append((m, r.modeled_m_per_yr))
    for m in data.site.measurements:
        rows.append((m, MODEL_VALUES[m.kind](data, hist, **dict(m.params))))
    return pd.DataFrame([{
        "question": m.what,
        "kind": m.kind,  # "geodetic" = the survey maps, split into the periods inside the tuning period
        "measured": m.shown_as or f"{_fmt(m.value)}{'' if m.uncertainty is None else f' ± {m.uncertainty:.2g}'} {m.unit}",
        "model": f"{_fmt(model)} {m.unit}",
        "grade": m.grade(model),
        "why_off": m.why_off,
        "source": m.source,
        "measured_value": m.value,
        "model_value": model,
    } for m, model in rows])


def station_comparison(hist, record: ClimateRecord, station: ClimateRecord,
                       reanalysis: ClimateRecord | None = None) -> pd.DataFrame:
    """The model's weather at a weather station against what the station measured, month by month.

    The model's month is the calibrated climatology plus that year's anomaly, exactly what the
    history run feeds the glacier, evaluated at the station's height that month. ``reanalysis_t_c`` is the
    temperature of ``reanalysis`` (default: ``record``) before calibration, e.g. the uncorrected
    ERA5-Land. Only months the station measured are returned.
    """
    anom = record.annual_anomalies(*hist.calibration_period)
    rows = []
    for month, obs in station.data.iterrows():
        if month.year not in anom.index or obs[["t_c", "p_mm"]].isna().all():
            continue
        dt, pf = anom.loc[month.year, "dt_c"], anom.loc[month.year, "p_ratio"]
        z = np.array(obs.get("z_m", station.elevation))  # stations can move (Yala Glacier did in 2018)
        i = month.month - 1
        rows.append({
            "month": month,
            "station_t_c": obs["t_c"],
            "model_t_c": float(hist.climate.monthly_temperature(z, dt)[i]),
            "reanalysis_t_c": float((reanalysis or record).data["t_c"].get(month, np.nan)),
            "station_p_mm": obs["p_mm"],
            "model_p_mm": float(hist.climate.monthly_precipitation(z, pf)[i] * 1000.0),
        })
    return pd.DataFrame(rows).set_index("month")


def yearly_mass_balance(hist, observed: dict[int, tuple[float, float]]) -> pd.DataFrame:
    """Model vs measured glacier-wide mass balance (m w.e.) for each measured year."""
    rows = []
    for year, (value, err) in observed.items():
        i = _year_rows(hist, year, year)
        if i.size:
            rows.append({"year": year, "measured": value, "uncertainty": err,
                         "model": float(hist.result.smb_glacier[i[0]] * RHO_ICE / RHO_WATER)})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- satellite thinning-rate maps

MAURER_2019 = ("Maurer et al. (2019), Science Advances 5(6), eaav7266, doi:10.1126/sciadv.aav7266; data: NASA NSIDC "
               "HMA_Glacier_dH v1, doi:10.5067/GGGSQ06ZR0R8 (KH-9 Hexagon and ASTER DEMs)")


def _raster_layer(path) -> str:
    """A GeoTIFF as is; for a NetCDF file, its thickness-change variable (not the uncertainty)."""
    import re

    import rasterio

    with rasterio.open(path) as src:
        subs = list(src.subdatasets)
    if not subs:
        return str(path)
    keep = [s for s in subs if re.search(r"dh|dz|thick|rate|change|elev", s.rsplit(":", 1)[-1], re.I)
            and not re.search(r"err|sig|unc|std|count|nobs|time|mask", s.rsplit(":", 1)[-1], re.I)]
    if not keep:
        raise ValueError(f"{path}: no thickness-change variable in {[s.rsplit(':', 1)[-1] for s in subs]}")
    return keep[0]


def load_thinning_maps(data: SiteData) -> dict[tuple[int, int], np.ndarray]:
    """The site's satellite thinning-rate maps on the model grid (m/yr), for the files that are on disk."""
    from himsim.glacier.sites import DATA_ROOT
    from himsim.grid import read_on_grid

    out = {}
    for period, name in data.site.thinning_maps:
        path = DATA_ROOT / name
        if path.is_file():
            rate = read_on_grid(_raster_layer(path), data.grid)
            valid = data.mask & np.isfinite(rate)
            if valid.any() and abs(float(np.median(rate[valid]))) > 10:
                raise ValueError(f"{path.name}: median {np.median(rate[valid]):.1f} per year over the glacier; expected a "
                                 "thinning RATE in m/yr. If the file holds total change, divide by the years first.")
            out[tuple(period)] = rate
    return out


def thinning_map_checks(data: SiteData, hist, record: ClimateRecord,
                        maps: dict[tuple[int, int], np.ndarray] | None = None) -> pd.DataFrame:
    """Glacier-wide surface-lowering rate (m/yr): satellite map vs model, one row per map.

    * A period inside the history run (e.g. 2000-2016) compares the modelled surface change over the same years.
    * A period before the run starts (e.g. 1975-2000) feeds that period's weather to the tuned climate on the start
      surface and averages the glacier-wide mass balance (m of ice per year). The glacier was a little bigger then,
      so this is an approximation, but it tests whether the model's response to warming gives the slower loss of
      those cooler decades, independently of the 2000-2020 tuning.
    """
    maps = load_thinning_maps(data) if maps is None else maps
    start = data.site.start_year
    snap = {int(round(y)) + start: s for y, s in zip(hist.result.snapshot_years, hist.result.snapshots)}
    tuned = f"{hist.calibration_period[0]}-{hist.calibration_period[1]}"
    rows = []
    for (a, b), rate in sorted(maps.items()):
        valid = data.mask & np.isfinite(rate)
        observed = float(np.mean(rate[valid])) if valid.any() else float("nan")
        if a >= start and b in snap:
            modeled = float(np.mean(snap[b][valid] - data.thickness[valid]) / (b - a))
            how = f"history run (inside the {tuned} tuning period, so only partly independent)"
        elif b <= start + 1:
            anom = record.annual_anomalies(*hist.calibration_period).loc[a:b - 1]
            modeled = float(np.mean([glacier_wide_smb(data.surface, data.mask, hist.climate, td, pf)
                                     for td, pf in zip(anom["dt_c"], anom["p_ratio"])]))
            how = f"tuned climate fed the {a}-{b - 1} weather on the {start} surface (before the tuning period)"
        else:
            continue
        rows.append({"period": f"{a}-{b}", "observed_m_per_yr": observed, "modeled_m_per_yr": modeled,
                     "cells": int(valid.sum()), "how": how, "source": MAURER_2019})
    return pd.DataFrame(rows)


def thinning_map_bands(data: SiteData, hist, period: tuple[int, int], rate: np.ndarray,
                       band_m: float = 100.0) -> pd.DataFrame:
    """Where the glacier thinned: satellite vs modelled lowering rate (m/yr) by start-surface elevation band."""
    a, b = period
    start = data.site.start_year
    snap = {int(round(y)) + start: s for y, s in zip(hist.result.snapshot_years, hist.result.snapshots)}
    modeled = (snap[b] - data.thickness) / (b - a)
    z = data.observed[start]
    valid = data.mask & np.isfinite(rate) & np.isfinite(z)
    edges = np.arange(np.floor(z[valid].min() / band_m) * band_m, z[valid].max() + band_m, band_m)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = valid & (z >= lo) & (z < hi)
        if sel.sum() >= 3:
            rows.append({"band": f"{lo:.0f}-{hi:.0f}", "cells": int(sel.sum()),
                         "observed_m_per_yr": float(np.mean(rate[sel])), "modeled_m_per_yr": float(np.mean(modeled[sel]))})
    return pd.DataFrame(rows)
