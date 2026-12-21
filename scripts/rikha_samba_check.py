"""Tune HimSim on Rikha Samba Glacier and print how it compares with what was measured.

    python scripts/fetch_hidden_valley_climate.py   # once, needs internet
    python scripts/rikha_samba_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from himsim.climate.hidden_valley import precipitation_cross_checks  # noqa: E402
from himsim.glacier.climate import ClimateParams  # noqa: E402
from himsim.glacier.history import prepare_history, site_record  # noqa: E402
from himsim.glacier.sites import SITES, prepare_site  # noqa: E402
from himsim.glacier.validation import (load_thinning_maps, reality_check, thinning_map_bands,  # noqa: E402
                                      thinning_map_checks, yearly_mass_balance)

pd.set_option("display.width", 160, "display.max_colwidth", 60)
site = SITES["Rikha Samba"]
data = prepare_site(site.name, 50.0)
record = site_record(site)
hist = prepare_history(data, record)
target = site.calibration_target

print(f"Tuned to {target.value:+.2f} ± {target.uncertainty:.2f} m w.e./yr, {target.first_year}-{target.end_year}: "
      f"temperature shift {hist.climate.t_annual_ref - ClimateParams.from_record(record, *hist.calibration_period).t_annual_ref:+.2f} degC "
      "(how much the reanalysis temperature had to move to match)")
print("\nRainfall level, mean of 2000-2019 at the station height:")
print(precipitation_cross_checks().drop(columns="source").to_string(index=False, float_format="%.0f"))
print("\nReality check (field data the model was not tuned to):")
print(reality_check(data, hist)[["question", "measured", "model", "grade"]].to_string(index=False))
print("\nYear by year mass balance (m w.e.), stakes vs model:")
print(yearly_mass_balance(hist, dict(site.yearly_mass_balance)).to_string(index=False, float_format="%.2f"))

maps = load_thinning_maps(data)
if maps:
    print("\nSatellite thinning maps (Maurer et al. 2019), glacier-wide lowering in m/yr (negative = thinning):")
    print(thinning_map_checks(data, hist, record, maps)[["period", "observed_m_per_yr", "modeled_m_per_yr", "how"]]
          .to_string(index=False, float_format="%.2f"))
    for period, rate in maps.items():
        if period[0] >= site.start_year:
            print(f"\nWhere it thinned, {period[0]}-{period[1]}, by height band (m/yr):")
            print(thinning_map_bands(data, hist, period, rate).to_string(index=False, float_format="%.2f"))
else:
    print("\nNo satellite thinning maps yet: see docs/rikha_samba.md, 'NASA thinning maps: download steps'.")
