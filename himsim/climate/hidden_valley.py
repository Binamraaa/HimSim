"""Hidden Valley, Mustang (Rikha Samba Glacier): the reference climate for Rikha Samba.

Hidden Valley lies north of Dhaulagiri, in the rain shadow of the main Himalaya: much drier than Langtang.

What we know from measurements:
  * ICIMOD and Nepal's Department of Hydrology and Meteorology (DHM) run an automatic weather station near
    the glacier snout, at about 5310 m, since September 2011 (with gaps) (Gurung et al. 2023, J. Glaciol.
    69(276), 723-736, doi:10.1017/jog.2022.93). The ICIMOD Regional Database System lists it as
    "Meteorological data from Rikha Samba automatic weather station" (doi:10.26066/RDS.26858, CC BY 4.0,
    28.7991 N 83.51449 E). The public download (Nov 2026) holds only the station sheet; the hourly data
    must be requested from ICIMOD. So HimSim has no station numbers to correct the temperature with yet.
  * Precipitation: about 450 mm in the hydrological year October 1998 - September 1999, measured in the valley
    (Fujita et al. 2001, as cited in Gurung et al. 2023). This is the only measured precipitation total for
    the glacier we have found. Two cross-checks, neither of them a measured yearly total for a stated period:
      - Gilbert et al. (2020, The Cryosphere 14, 1273-1288, doi:10.5194/tc-14-1273-2020) give 370 mm per year
        for Hidden Valley.
      - Gurung et al. (2023, supplement Table S1) found the station's daily precipitation is about 0.24 x the
        ERA5-Land value (r = 0.47, Oct 2011 - Sep 2015). ``precipitation_cross_checks`` reports what both
        imply for this record, so a student can see how much the choice matters.

What the model uses (``load_record``):
  * Temperature: ERA5-Land, adjusted to 5310 m by Open-Meteo. Not corrected to the station (no data yet).
  * Cooling with height: the measured monthly lapse rates from Langtang (Kyanjing -> Yala Base Camp,
    ``kyanjin.KYANJIN_TO_BASE_CAMP_LAPSE``). Gurung et al. (2023) also used Langtang lapse rates for this
    glacier, for the same reason: none are measured in Hidden Valley. A drier valley may cool faster with
    height than Langtang does, so this is a borrowed number, not a measured one.
  * Precipitation: ERA5 month-to-month and year-to-year pattern, rescaled so that ERA5's October 1998 -
    September 1999 total equals the measured 450 mm.
The record is stored in ``data/hidden_valley_monthly.csv`` and built with
``scripts/fetch_hidden_valley_climate.py`` (needs internet).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from himsim.climate.kyanjin import KYANJIN_TO_BASE_CAMP_LAPSE, LAPSE_YEARS
from himsim.climate.openmeteo import daily_to_monthly, fetch_daily
from himsim.climate.record import ClimateRecord

DATA_FILE = Path(__file__).resolve().parent / "data" / "hidden_valley_monthly.csv"

GURUNG_2023 = ("Gurung et al. (2023), Journal of Glaciology 69(276), 723-736, doi:10.1017/jog.2022.93")


@dataclass(frozen=True)
class Station:
    name: str
    lat: float
    lon: float
    elevation: float
    data_doi: str
    elevation_source: str
    location_source: str


RIKHA_SAMBA_AWS = Station(
    name="Rikha Samba AWS (Hidden Valley)",
    lat=28.7991,  # ICIMOD RDS station sheet
    lon=83.51449,
    elevation=5310.0,
    data_doi="10.26066/RDS.26858",
    elevation_source=GURUNG_2023,
    location_source="ICIMOD Regional Database System, doi:10.26066/RDS.26858 (station sheet)",
)

# The one measured precipitation total: hydrological year Oct 1998 - Sep 1999.
PRECIP_REFERENCE_MM = 450.0
PRECIP_REFERENCE_PERIOD = ("1998-10-01", "1999-09-01")  # first and last month (month-start dates)
PRECIP_REFERENCE_SOURCE = "Fujita et al. (2001), as cited in " + GURUNG_2023

# Cross-checks (not used by the model; see ``precipitation_cross_checks``).
GILBERT_ANNUAL_MM = 370.0
GILBERT_SOURCE = "Gilbert et al. (2020), The Cryosphere 14, 1273-1288, doi:10.5194/tc-14-1273-2020"
STATION_PER_ERA5LAND = 0.24  # station daily precipitation / ERA5-Land, Oct 2011 - Sep 2015 (r = 0.47)
STATION_PER_ERA5LAND_SOURCE = GURUNG_2023 + ", supplement Table S1"


def build_monthly(start: str = "1960-01-01", end: str = "2025-12-31") -> tuple[pd.DataFrame, list[dict]]:
    """Download the raw monthly series (both reanalyses) for the Rikha Samba AWS. Needs internet."""
    s = RIKHA_SAMBA_AWS
    land, meta_land = fetch_daily(s.lat, s.lon, s.elevation, start, end, model="era5_land")
    era5, meta_era5 = fetch_daily(s.lat, s.lon, s.elevation, start, end, model="era5")
    m_land, m_era5 = daily_to_monthly(land), daily_to_monthly(era5)
    frame = pd.DataFrame({
        "t_era5land_c": m_land["t_c"].round(2),
        "p_era5land_mm": m_land["p_mm"].round(1),
        "t_era5_c": m_era5["t_c"].round(2),
        "p_era5_mm": m_era5["p_mm"].round(1),
    })
    frame.index.name = "month"
    return frame, [meta_land, meta_era5]


def read_raw() -> pd.DataFrame:
    return pd.read_csv(DATA_FILE, comment="#", parse_dates=["month"], index_col="month")


def available() -> bool:
    return DATA_FILE.is_file()


def load_record(scale_precip_to_measurement: bool = True, langtang_lapse_rates: bool = True) -> ClimateRecord:
    """The Hidden Valley reference record used by the model (see module docstring)."""
    raw = read_raw()
    record = ClimateRecord(
        name="Hidden Valley (ERA5-Land temperature, ERA5 precipitation)",
        elevation=RIKHA_SAMBA_AWS.elevation,
        data=pd.DataFrame({"t_c": raw["t_era5land_c"], "p_mm": raw["p_era5_mm"]}),
        sources=[
            f"Temperature: ERA5-Land (Muñoz-Sabater et al. 2021) via Open-Meteo, adjusted to "
            f"{RIKHA_SAMBA_AWS.elevation:.0f} m (the Rikha Samba weather station's height, {GURUNG_2023}); "
            "not corrected to the station, whose data are not public yet",
            "Precipitation pattern: ERA5 (Hersbach et al. 2020) via Open-Meteo",
        ],
    )
    if scale_precip_to_measurement:
        a, b = PRECIP_REFERENCE_PERIOD
        record = record.with_precip_scaled_to_total(
            PRECIP_REFERENCE_MM, a, b,
            f"Precipitation rescaled so the October 1998 - September 1999 total equals the "
            f"{PRECIP_REFERENCE_MM:.0f} mm measured in Hidden Valley ({PRECIP_REFERENCE_SOURCE}); "
            "one measured year sets the level for every year")
    if langtang_lapse_rates:
        record = record.with_monthly_lapse(
            [v / 1000.0 for v in KYANJIN_TO_BASE_CAMP_LAPSE],
            f"Cooling with height: borrowed from Langtang, where it was measured for each calendar month between "
            f"the Kyanjing (3862 m) and Yala Base Camp (5090 m) stations over {sum(LAPSE_YEARS)} months, 2012-2019. "
            f"None are measured in Hidden Valley; {GURUNG_2023} also used Langtang lapse rates here")
    return record


def precipitation_cross_checks(first: int = 2000, last: int = 2019) -> pd.DataFrame:
    """Mean yearly precipitation at the station height, ``first``-``last``, under each way of setting its level.

    Rows: the model's choice (450 mm in 1998/99), Gilbert's 370 mm/yr applied as a long-term mean, and
    ERA5-Land x 0.24 (the station-to-reanalysis ratio). Raw ERA5 and ERA5-Land are shown for scale.
    """
    raw = read_raw()
    yearly = raw.loc[f"{first}-01-01":f"{last}-12-31", ["p_era5_mm", "p_era5land_mm"]]
    yearly = yearly.groupby(yearly.index.year).sum().mean()
    model = load_record(langtang_lapse_rates=False).annual().loc[first:last, "p_mm"].mean()
    rows = [
        ("Model: ERA5 scaled to 450 mm in Oct 1998 - Sep 1999", model, PRECIP_REFERENCE_SOURCE),
        ("Gilbert et al. (2020): 370 mm per year", GILBERT_ANNUAL_MM, GILBERT_SOURCE),
        ("ERA5-Land x 0.24 (station / reanalysis ratio)", yearly["p_era5land_mm"] * STATION_PER_ERA5LAND,
         STATION_PER_ERA5LAND_SOURCE),
        ("Raw ERA5 (not corrected)", yearly["p_era5_mm"], "Hersbach et al. (2020) via Open-Meteo"),
        ("Raw ERA5-Land (not corrected)", yearly["p_era5land_mm"], "Muñoz-Sabater et al. (2021) via Open-Meteo"),
    ]
    return pd.DataFrame(rows, columns=["how", "mm_per_year", "source"])
