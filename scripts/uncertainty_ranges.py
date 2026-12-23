"""How much does the headline ice loss depend on inputs nobody has measured?

    python scripts/uncertainty_ranges.py rikha-samba
    python scripts/uncertainty_ranges.py yala

Changes one uncertain input at a time, tunes the model again to the same measured ice loss, replays the weather to
today and prints the ice lost. The lowest and highest results are ``Glacier.lost_range`` in web/core.py, shown beside
the big number on the website. It is a range of *what we tried*, not a confidence interval: inputs that are wrong at
the same time could push the loss further, and errors all runs share don't show up here.
"""

from __future__ import annotations

import argparse
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from himsim.constants import WE_TO_ICE
from himsim.glacier.climate import ClimateParams, Scenario
from himsim.glacier.history import historical_scenario
from himsim.glacier.model import simulate
from himsim.glacier.smb import annual_smb, calibrate_temperature
from web import core


def lost_pct(data, record, period, target_ice, **overrides) -> float:
    base = ClimateParams.from_record(record, *period, **overrides)
    anom = record.annual_anomalies(*period).loc[period[0]:period[1] - 1]
    climate = calibrate_temperature(data.surface, data.mask, base, target_ice,
                                    yearly_forcing=list(zip(anom["dt_c"], anom["p_ratio"])))
    run = simulate(data.bed, data.thickness, data.grid.dx, climate,
                   historical_scenario(record, data.site.start_year, record.last_year + 1, period),
                   accumulation_mask=data.mask, ice_domain=data.ice_domain)
    return 100.0 - run.volume_remaining_pct


def lost_pct_monthly(data, record, period, target_ice) -> float:
    """The same, but every year gets its own 12 months of weather instead of one yearly shift."""
    base = ClimateParams.from_record(record, *period)
    z = data.surface[data.mask]

    def climate(year, shift):
        d = record.data.loc[f"{year}-01-01":f"{year}-12-31"]
        t, p = d["t_c"].to_numpy(), d["p_mm"].to_numpy()
        return base.with_changes(t_annual_ref=float(t.mean()) + shift, seasonal_t=tuple(t - t.mean()),
                                 p_annual_ref=float(p.sum()) / 1000.0, precip_share=tuple(p / p.sum()))

    shift = brentq(lambda s: np.mean([annual_smb(z, climate(y, s)).mean() for y in range(*period)]) - target_ice, -15, 15)
    h = data.thickness
    for year in range(data.site.start_year, record.last_year + 1):
        h = simulate(data.bed, h, data.grid.dx, climate(year, shift), Scenario(years=1),
                     accumulation_mask=data.mask, ice_domain=data.ice_domain).final_thickness
    return 100.0 * (1.0 - h.sum() / data.thickness.sum())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("glacier", choices=sorted(core.GLACIERS))
    m = core.model(parser.parse_args().glacier)
    data, record, period, target = m.data, m.record, m.period, m.hist.target_rate

    def thicker(f):
        h = data.thickness * f
        return replace(data, thickness=h, bed=data.surface - h)

    def wetter(f):
        return replace(record, data=record.data.assign(p_mm=record.data["p_mm"] * f))

    # ± of the measured ice loss (m w.e./yr): Hugonnet et al. (2021); Sunako et al. (2023), 1981-2007
    error = (0.14 if m.glacier.slug == "rikha-samba" else 0.16) * WE_TO_ICE
    runs = {
        "website settings": lost_pct(data, record, period, target),
        "measured ice loss, low end": lost_pct(data, record, period, target + error),
        "measured ice loss, high end": lost_pct(data, record, period, target - error),
        "starting ice 30 % thicker": lost_pct(thicker(1.3), record, period, target),
        "starting ice 30 % thinner": lost_pct(thicker(0.7), record, period, target),
        "30 % more rain and snow": lost_pct(data, wetter(1.3), period, target),
        "18 % less rain and snow": lost_pct(data, wetter(370 / 450), period, target),
        "melt factors 9.7 / 5.4 (Shea et al. 2015, calibrated)": lost_pct(data, record, period, target,
                                                                         ddf=0.0097, ddf_snow=0.0054),
        "no increase of rain and snow with height": lost_pct(data, record, period, target, p_gradient=0.0),
        "each month's own weather": lost_pct_monthly(data, record, period, target),
    }
    if m.glacier.slug == "rikha-samba":  # the other reanalysis (Yala's record is corrected to a station instead)
        from himsim.climate.hidden_valley import read_raw

        era5 = replace(record, data=record.data.assign(t_c=read_raw()["t_era5_c"]))
        runs["ERA5 instead of ERA5-Land temperature"] = lost_pct(data, era5, period, target)
    print(pd.Series(runs, name="ice lost (%)").round(1).to_string())
    print(f"range, one input at a time: {min(runs.values()):.1f} to {max(runs.values()):.1f} %")
    both = lost_pct_monthly(data, record, period, target + error)
    print(f"two at once (each month's own weather, low end of the measured loss): {both:.1f} %")


if __name__ == "__main__":
    main()
