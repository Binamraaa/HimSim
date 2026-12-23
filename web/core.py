"""HimSim student website: everything behind the pages, without a web server.

No physics here: every number comes from ``himsim`` with the standard (literature) settings, and every chart from
``himsim.viz``, so the website and the Streamlit teacher lab show the same results. Teachers change model settings
in the lab. Two front doors use this module and must give identical answers:

* ``web/api.py``: FastAPI server (``python -m web``), adds HTTP validation;
* ``web/browser.py``: the static site, where this code runs inside the student's browser (Pyodide).

So this module must import neither FastAPI nor pydantic, nor rasterio/pyproj (unavailable in the browser).
Without the survey DEMs and station files, set ``HIMSIM_WEB_BUNDLE`` to a bundle built with
``python -m web.bundle``; see ``web/bundle.py``.
"""

from __future__ import annotations

import calendar
import json
import logging
import math
import os
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import markdown
import numpy as np
import pandas as pd

from himsim import viz
from himsim.climate.icimod_aws import KYANJING, STATIONS, YALA_BASE_CAMP, YALA_GLACIER, lapse_rates, load_aws
from himsim.climate.kyanjin import AWS_MINUS_ERA5LAND, KYANJIN, KYANJIN_TO_BASE_CAMP_LAPSE, load_record
from himsim.glacier import PRESETS, ClimateChange, ClimateParams, FlowParams, prepare_site, simulate
from himsim.glacier.climate import MONTH_NAMES
from himsim.glacier.history import HistoryRun, prepare_history
from himsim.glacier.sites import SiteData
from himsim.glacier.smb import annual_smb, equilibrium_line_altitude
from himsim.glacier.validation import reality_check, station_comparison, yearly_mass_balance

SITE, DX = "Yala", 50.0  # the default glacier and the usual model grid (a glacier can set its own)
POOL_M3 = 2500.0  # an Olympic swimming pool: 50 m × 25 m × 2 m
BASELINE = "Today's climate continues"
DEFAULT_PRESET = "+2 °C by 2100"
EXPLAINER = Path(__file__).resolve().parents[1] / "app" / "how_it_works.md"
log = logging.getLogger("himsim.web")


# ---------------------------------------------------------------- the glaciers the site can show
OPEN_DATA_URL = "https://github.com/Binamraaa/himsim/blob/main/docs/rikha_samba.md"


def _hidden_valley_record():
    from himsim.climate import hidden_valley

    return hidden_valley.load_record()


def _hidden_valley_available() -> bool:
    from himsim.climate import hidden_valley

    return hidden_valley.available()


@dataclass(frozen=True)
class Glacier:
    """Everything the website says about one glacier. Adding a glacier = a ``GlacierSite`` (himsim/glacier/sites.py),
    its climate record, and one entry in ``GLACIERS``; every page then works for it."""

    slug: str  # in the address: ?glacier=<slug>
    site: str  # key of himsim.glacier.sites.SITES
    name: str
    short: str
    place: str
    weather_place: str  # where the weather record is for, as students read it
    record: object  # () -> ClimateRecord
    start_map: str  # what the model's starting surface is, for "How do we know?"
    precip_mm: float | None = None  # measured yearly precipitation to quote; None = the record's 1981-2010 mean
    smb_range: tuple[float, float] = (4800.0, 6000.0)  # heights for the snow-and-melt chart
    station_story: bool = False  # the Langtang weather-station checks (Yala only)
    data_note: dict | None = None  # a note shown on every page, e.g. how much open data there is
    ready: object = None  # () -> bool: can this glacier be built here (data present)?
    dx: float = DX  # model grid (m). Coarser where 50 m would make each website run take minutes.
    # 3D ground colours when no satellite picture is saved (web/static/ground/, scripts/fetch_ground_colours.py):
    # rock colour by height (0 = lowest point in view, 1 = highest), and an optional meadow colour below a height.
    ground: dict | None = None
    # Honesty about the headline: the ice loss (%) over the replay when one uncertain input at a time is changed
    # (scripts/uncertainty_ranges.py), and what is measured, estimated or assumed (shown on "Can we trust it?").
    lost_range: tuple[int, int] | None = None
    assumptions: tuple[tuple[str, str, str], ...] = ()  # (what, label, plain-language explanation)
    precip_note: str = ""  # shown under the "Rain and snow" slider
    measured_since: str = ""  # for the first line of the page
    explainer_note: str = ""  # Markdown shown above the explainer, which is written about Yala


# What both glaciers share. Labels: Measured, Adjusted, Borrowed, Estimated, Assumed, Simplified.
SHARED_ASSUMPTIONS: tuple[tuple[str, str, str], ...] = (
    ("How fast snow and ice melt", "Borrowed",
     "5.3 mm of water a day for snow and 8.63 mm for bare ice, for each degree above freezing. These are values used in "
     "a study of the Everest region (Shea et al. 2015), not measured on this glacier."),
    ("Snow or rain", "Assumed", "All snow at 0 °C or colder, all rain at 2 °C or warmer, and a mix in between."),
    ("Each year's weather", "Simplified",
     "For each past year the model shifts all 12 months by the same amount: how much warmer or colder that whole year "
     "was. So a mild winter counts as if the summer had been warm too. This is one big reason single years are off."),
    ("Ice flow", "Simplified",
     "The ice only bends and flows inside, as if it were at melting point everywhere. It doesn't slide over the rock."),
    ("Left out", "Simplified",
     "Sunshine and shade, fresh snow brightening the ice, avalanches, wind-blown snow, and stones on the ice."),
)

GLACIERS: dict[str, Glacier] = {g.slug: g for g in (
    Glacier(slug="yala", site="Yala", name="Yala Glacier", short="Yala", place="Langtang valley, Nepal",
            weather_place=KYANJIN.name, record=load_record, precip_mm=KYANJIN.annual_precip_mm,
            start_map="Scientists mapped the glacier's surface in {surveys}. The model starts from the {start} map",
            station_story=True, lost_range=(49, 74), measured_since="for over 40 years",
            precip_note="The model leaves out how fresh snow brightens the ice, so the real glacier probably reacts "
                        "more strongly to snow than this.",
            assumptions=(
                ("Shape of the ice surface", "Measured", "Survey maps from 1981, 2007 and 2015."),
                ("Edge of the glacier in 1981", "Assumed",
                 "The model uses the outline mapped in 2000 (2.1 km²). The survey team gives a larger area for 1981, "
                 "2.42 km² (Sunako et al. 2023), so the model leaves out some ice that was there."),
                ("Ice thickness and the rock below", "Estimated",
                 "Worked out from the slope of the surface and from how much ice glaciers of this size usually hold. "
                 "The radar volume from 2009 was kept aside as a test, and the model matches it."),
                ("Temperature", "Adjusted",
                 "A computer reconstruction, corrected month by month to the Kyanjing weather station, then raised by "
                 "0.24 °C to match the measured ice loss."),
                ("Rain and snow", "Adjusted",
                 "The pattern comes from a computer reconstruction, the amount (867 mm a year) from the gauge at Kyanjin. "
                 "That it grows by 5 % for every 100 m you climb is assumed."),
            ) + SHARED_ASSUMPTIONS,
            # Langtang: grey gneiss and granite, with brown-green alpine grass on the lower slopes (below ~4,800 m)
            ground={"rock": [[0.0, "#8f8a80"], [0.5, "#86827b"], [1.0, "#74716d"]], "meadow": "#7f7f55",
                    "meadow_below_m": 4800}),
    Glacier(slug="rikha-samba", site="Rikha Samba", name="Rikha Samba Glacier", short="Rikha Samba",
            place="Hidden Valley, Mustang, Nepal", weather_place="Hidden Valley", record=_hidden_valley_record,
            start_map="There are no survey maps of Rikha Samba. The model starts from the shape of the land that a "
                      "radar on the Space Shuttle measured in {start}",
            smb_range=(5100.0, 6700.0), ready=_hidden_valley_available,
            # At 50 m (and 100 m) its thick ice on steep slopes forces time steps of hours, so a run takes minutes;
            # at 150 m a century runs in about a second and the glacier still has ~280 cells (6.3 km²).
            dx=150.0,
            lost_range=(17, 30), measured_since="on the ground since 1974, with yearly stake measurements since 2011",
            precip_note="On this glacier the model reacts too weakly to rain and snow. 20 % more or less changes its yearly "
                        "balance by about 0.1 m of water; a detailed field-based study found 0.35 to 0.44 m (Gurung et al. "
                        "2023). Trust the direction, not the size.",
            assumptions=(
                ("Shape of the ice surface in 2000", "Measured",
                 "By radar from the Space Shuttle. Radar can see a few metres into dry snow, so the surface may read a "
                 "little too low."),
                ("Ice thickness and the rock below", "Estimated",
                 "Worked out from the slope of the surface and from how much ice glaciers of this size usually hold. "
                 "Making all the ice 30 % thicker or thinner changes the loss since 2000 to 19 % or 30 %."),
                ("Temperature", "Adjusted",
                 "A computer reconstruction, raised by 2.1 °C so that the ice loss matches the satellites. That is a big "
                 "correction. Even so, the model's 2014 is about 2 °C colder than the yearly average published for the "
                 "station near the glacier (−5 °C, Gilbert et al. 2020)."),
                ("Weather since 2020", "Uncertain",
                 "Two computer reconstructions disagree by about half a degree in these years. We found no published stake "
                 "measurements after 2021 to check them, so the fast loss since 2022 is the least certain part."),
                ("Cooling with height", "Borrowed", "Measured in Langtang, not here."),
                ("Rain and snow", "Assumed",
                 "One measured year (450 mm, 1998/99) sets the amount for every year. That it grows by 5 % for every "
                 "100 m you climb is assumed."),
                ("Size of a grid square", "Simplified",
                 "150 m, so the narrow tongue is only one to five squares wide."),
            ) + SHARED_ASSUMPTIONS,
            explainer_note=(
                "### For Rikha Samba, some of this is different\n\n"
                "This page was written about Yala Glacier. The rules are the same for Rikha Samba, but the inputs are not:\n\n"
                "| What the model needs | Rikha Samba |\n|---|---|\n"
                "| Starting surface | Space Shuttle radar map, February 2000 |\n"
                "| Glacier outline | Randolph Glacier Inventory 6.0 (RGI60-15.04847) |\n"
                "| Grid squares | 150 m wide |\n"
                "| Weather | ERA5-Land temperature for 5310 m, **not** corrected to a station; ERA5 rain and snow scaled to "
                "one measured year (450 mm) |\n"
                "| Cooling with height | Borrowed from Langtang |\n"
                "| Calibration | Temperature raised by 2.13 °C to match the ice loss that satellites measured for "
                "2000–2020 (Hugonnet et al. 2021) |\n"
                "| Checks | See *Can we trust it?* |\n\n"
                "Numbers below about survey maps, Kyanjin, Yala Base Camp and radar volumes belong to Yala.\n"),
            # Hidden Valley: dry rain shadow on grey and buff Tethyan limestone and shale. No plants at these heights,
            # dusty grey-brown scree, darker grey cliffs higher up.
            ground={"rock": [[0.0, "#a69886"], [0.4, "#948776"], [0.75, "#7f766c"], [1.0, "#6e6862"]]},
            data_note={
                "title": "Built from sparser open data",
                "body": "Yala has decades of open survey maps and weather-station records, so its model can be checked "
                        "closely. Rikha Samba lies in the dry rain shadow north of Dhaulagiri, and far less of what has been "
                        "measured there is openly shared: one year of rain, no open station records, and a satellite average "
                        "instead of survey maps. The model gets the average ice loss and the snowline about right. It misses "
                        "most single years, reacts too weakly to rain and snow, and melts the tongue too slowly. Use it to "
                        "explore, not to predict. Every dataset that becomes open, from a weather station to a "
                        "radar survey, makes glaciers like this one easier to understand.",
                "link": OPEN_DATA_URL,
                "link_text": "How close is the model, and what data would help?",
            }),
)}
DEFAULT_GLACIER = "yala"


def glacier(slug: str | None = None) -> Glacier:
    slug = (slug or DEFAULT_GLACIER).strip().lower()
    if slug not in GLACIERS:
        raise ValueError(f"unknown glacier {slug!r}; choose one of {sorted(GLACIERS)}")
    return GLACIERS[slug]


def _bundle_path(slug: str) -> Path | None:
    """The deploy bundle for a glacier: HIMSIM_WEB_BUNDLE is Yala's (as before); other glaciers sit beside it."""
    base = os.environ.get("HIMSIM_WEB_BUNDLE")
    if not base:
        return None
    base = Path(base)
    return base if slug == DEFAULT_GLACIER else base.with_name(f"{slug.replace('-', '_')}_bundle.pkl.gz")


def glacier_available(slug: str) -> bool:
    g = glacier(slug)
    path = _bundle_path(slug)
    if path is not None:
        return path.exists()
    if g.ready is not None:
        return bool(g.ready())
    from himsim.glacier.sites import SITES, missing_dems

    return not missing_dems(SITES[g.site])


def glaciers() -> dict:
    """The glacier picker: every glacier, whether it can be shown here, and its note."""
    return {"default": DEFAULT_GLACIER, "glaciers": [
        {"slug": g.slug, "name": g.name, "short": g.short, "place": g.place, "available": glacier_available(g.slug),
         "data_note": g.data_note} for g in GLACIERS.values()]}


# ---------------------------------------------------------------- model state (built once, then cached)
@dataclass(frozen=True)
class Model:
    data: SiteData
    record: object
    period: tuple[int, int]
    hist: HistoryRun
    stations: dict | None = None  # station-check statistics (from a deploy bundle); None = read the station files
    slug: str = DEFAULT_GLACIER  # which entry of GLACIERS (old Yala bundles predate this field)
    relief: dict | None = None  # finer terrain for the 3D view only (display_relief); never used by the model

    @property
    def glacier(self) -> Glacier:
        return glacier(getattr(self, "slug", DEFAULT_GLACIER))

    @property
    def today(self) -> int:
        return self.hist.present_year

    @property
    def heights(self) -> np.ndarray:
        return self.data.observed[self.period[0]][self.data.mask]

    def measured_points(self) -> list[tuple[int, float, float, str]]:
        return [(dict(m.params)["year"], m.value, (m.high or m.value) - m.value, f"Measured {dict(m.params)['year']} (radar)")
                for m in self.data.site.measurements if m.kind == "volume"]


_lock = threading.Lock()
_models: dict[str, Model] = {}


def calibration_period(data: SiteData) -> tuple[int, int]:
    """The years the model is tuned on: the satellite target's period, or the first to the last survey map."""
    goal = data.site.calibration_target
    return (goal.first_year, goal.end_year) if goal is not None else (data.site.start_year, max(data.observed))


def build_model(with_station_summary: bool = False, slug: str = DEFAULT_GLACIER) -> Model:
    """Build a glacier from its DEMs and climate record with standard settings (~15 s the first time, then cached)."""
    g = glacier(slug)
    data, record = prepare_site(g.site, g.dx), g.record()
    period = calibration_period(data)
    base = ClimateParams.from_record(record, *period)
    hist = prepare_history(data, record, FlowParams(), base)
    stations = (station_summary(hist, record, _stations()) if g.station_story and with_station_summary and _stations()
                else None)
    return Model(data, record, period, hist, stations, slug=g.slug, relief=display_relief(data))


# ---------------------------------------------------------------- finer terrain for the 3D view (looks only)
RELIEF_DX_M = 30.0  # Copernicus GLO-30's own spacing: the finest open DEM that covers every glacier here
RELIEF_SOURCE = "Copernicus DEM GLO-30"


def display_relief(data: SiteData) -> dict | None:
    """Copernicus GLO-30 heights on a grid ``R`` times finer than the model grid, for the 3D view only.

    The model works on its own grid (50 m for Yala, 150 m for Rikha Samba), which rounds off ridges and gullies
    narrower than a few cells. The 3D view adds back only the *fine detail* of this 30 m map (see ``_scene_relief``),
    so the model's heights at its own grid points, its bed, its ice and its outline are all unchanged. Node (I, J) of
    the fine grid sits at model-cell coordinate (I / R, J / R), counted from the first cell centre, the same way the
    3D view interpolates the model grid. Needs internet the first time (cached in data/cache); None if unavailable.
    """
    from himsim.dem import read_copernicus
    from himsim.grid import Grid

    g = data.grid
    r = max(1, int(round(g.dx / RELIEF_DX_M)))
    fdx = g.dx / r
    fine = Grid(xmin=g.xmin + g.dx / 2 - fdx / 2, ymax=g.ymax - g.dx / 2 + fdx / 2, dx=fdx,
                nx=(g.nx - 1) * r + 1, ny=(g.ny - 1) * r + 1, crs=g.crs)
    try:
        heights = read_copernicus(fine)
    except Exception as exc:  # no internet and nothing cached: the 3D view falls back to the model grid
        log.warning("No finer terrain for the 3D view (%s): %s", type(exc).__name__, exc)
        return None
    return {"r": r, "dx": fdx, "heights": heights.astype(np.float32), "source": RELIEF_SOURCE}


def _catmull_rom_up(a: np.ndarray, per: int) -> np.ndarray:
    """Upsample ``a`` (ny, nx) to ((ny-1)*per+1, (nx-1)*per+1) with the same clamped Catmull-Rom spline that
    glacier3d.js uses to smooth the model grid, so the two agree exactly at the model's grid points."""
    def along(arr: np.ndarray, axis: int) -> np.ndarray:
        n = arr.shape[axis]
        pos = np.arange((n - 1) * per + 1) / per
        i = np.minimum(np.floor(pos).astype(int), n - 1)
        t = pos - i
        take = lambda k: np.take(arr, np.clip(i + k, 0, n - 1), axis=axis)  # noqa: E731
        p0, p1, p2, p3 = take(-1), take(0), take(1), take(2)
        shape = [1] * arr.ndim
        shape[axis] = len(t)
        t = t.reshape(shape)
        return p1 + 0.5 * t * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0)))
    return along(along(a, 0), 1)


def _scene_relief(relief: dict, crop: dict, nx: int, ny: int, max_per: int = 6) -> dict:
    """The fine terrain *detail* for one 3D scene: Copernicus minus its own smoothed version at the scene's grid
    points, so adding it changes nothing at those points (the model's heights) and only restores what lies between.
    ``per`` = detail samples per scene cell; whole metres."""
    r0, c0, step = crop["row0"], crop["col0"], crop["step"]
    p = step * relief["r"]  # fine samples per scene cell
    q = next(d for d in range(1, p + 1) if p % d == 0 and p // d <= max_per)  # thin out if that is very fine
    per = p // q
    h = relief["heights"]
    rows = r0 * relief["r"] + q * np.arange((ny - 1) * per + 1)
    cols = c0 * relief["r"] + q * np.arange((nx - 1) * per + 1)
    sub = h[np.ix_(rows, cols)].astype(float)
    sub = np.where(np.isfinite(sub), sub, np.nanmean(sub))
    detail = sub - _catmull_rom_up(sub[::per, ::per], per)
    return {"per": int(per), "nx": int(len(cols)), "ny": int(len(rows)), "dx": float(relief["dx"] * q),
            "detail": np.round(detail).astype(int).ravel().tolist(), "source": relief["source"]}


def model(slug: str | None = None) -> Model:
    """A glacier and its replay to today: from its deploy bundle if ``HIMSIM_WEB_BUNDLE`` is set, else the DEMs."""
    g = glacier(slug)
    with _lock:
        if g.slug not in _models:
            path = _bundle_path(g.slug)
            if path is not None:
                from web import bundle

                m = bundle.load(path)
                if getattr(m, "slug", DEFAULT_GLACIER) != g.slug:
                    m = Model(m.data, m.record, m.period, m.hist, m.stations, slug=g.slug,
                              relief=getattr(m, "relief", None))
                _models[g.slug] = m
                log.info("Loaded %s from %s", g.name, path)
            else:
                _models[g.slug] = build_model(slug=g.slug)
    return _models[g.slug]


@lru_cache(maxsize=256)
def future(warming: float, precip_pct: int, gradual: bool, end_year: int, slug: str = DEFAULT_GLACIER):
    m = model(slug)
    change = ClimateChange(warming=warming, precip=precip_pct / 100, gradual=gradual)
    run = simulate(m.data.bed, m.hist.present_thickness, m.data.grid.dx, m.hist.present_climate,
                   change.scenario(m.today, end_year), FlowParams(),
                   accumulation_mask=m.data.mask, ice_domain=m.data.ice_domain)
    return change, run


# ---------------------------------------------------------------- helpers
def fig_json(fig) -> dict:
    return json.loads(fig.to_json())  # plotly's encoder turns NaN into null


def finite(v) -> float | None:
    v = float(v)
    return v if math.isfinite(v) else None


def million_m3(volume_m3: float) -> str:
    return f"{volume_m3 / 1e6:,.0f} million m³"


def stat(label: str, value: str, delta: str | None = None, tone: str = "neutral", help: str = "") -> dict:
    return {"label": label, "value": value, "delta": delta, "tone": tone, "help": help}


@dataclass(frozen=True)
class ScenarioIn:
    """A student's climate idea. Same limits as the website's sliders; ``ValueError`` outside them."""

    warming: float = 2.0  # °C, relative to today's climate
    precip_pct: int = 0  # % change in rain and snow
    gradual: bool = True
    end_year: int = 2100

    LIMITS = {"warming": (-2.0, 5.0), "precip_pct": (-50, 50), "end_year": (2050, 2200)}

    def __post_init__(self):
        for name, (lo, hi) in self.LIMITS.items():
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise ValueError(f"{name} must be a number from {lo} to {hi}, got {v!r}")
        if not isinstance(self.gradual, bool):
            raise ValueError(f"gradual must be true or false, got {self.gradual!r}")

    @classmethod
    def from_dict(cls, d: dict | None) -> ScenarioIn:
        d = dict(d or {})
        unknown = set(d) - {"warming", "precip_pct", "gradual", "end_year"}
        if unknown:
            raise ValueError(f"unknown scenario field(s): {sorted(unknown)}")
        return cls(**d)

    def key(self) -> tuple[float, int, bool, int]:
        return round(self.warming, 1), int(5 * round(self.precip_pct / 5)), self.gradual, int(10 * round(self.end_year / 10))


MAX_KEPT = len(viz.CATEGORICAL) - 1


@dataclass(frozen=True)
class FutureIn:
    scenario: ScenarioIn = field(default_factory=ScenarioIn)
    kept: tuple[ScenarioIn, ...] = ()

    def __post_init__(self):
        if len(self.kept) > MAX_KEPT:
            raise ValueError(f"at most {MAX_KEPT} kept scenarios")

    @classmethod
    def from_dict(cls, d: dict | None) -> FutureIn:
        d = dict(d or {})
        return cls(ScenarioIn.from_dict(d.get("scenario")), tuple(ScenarioIn.from_dict(k) for k in d.get("kept") or ()))


def outcome(run, today: int, end_year: int) -> str:
    if run.year_vanished is not None:
        return f"is gone by about **{today + run.year_vanished:.0f}**"
    return f"keeps **{run.volume_remaining_pct:.0f} %** of today's ice in {end_year}"


def series(name: str, run, today: int) -> dict:
    df = run.to_frame()
    return {"name": name, "year": [int(today + y) for y in run.years],
            "volume_million_m3": [round(v * 1000, 2) for v in df["volume_km3"]],
            "area_km2": [round(a, 3) for a in df["area_km2"]], "snowline_m": [round(e, 1) for e in df["ela_m"]]}


# ---------------------------------------------------------------- pages
def _how_know(m: Model) -> str:
    g, start = m.glacier, m.data.site.start_year
    surveys = ", ".join(str(y) for y in sorted(int(y) for y in m.data.observed))
    return (g.start_map.format(surveys=f"**{surveys}**", start=start) +
            f" and is fed the **weather of every year** since, as reconstructed for {g.weather_place} (see Learn more). "
            "How thick the ice was at the start is an estimate, not a measurement.")


def overview(slug: str | None = None) -> dict:
    m = model(slug)
    g = m.glacier
    hist, period, today = m.hist, m.period, m.today
    v0, v_now = hist.result.volume[0], hist.result.volume[-1]
    ela_then, ela_now = equilibrium_line_altitude(hist.climate), equilibrium_line_altitude(hist.present_climate)
    zg = m.heights
    measured = m.measured_points()
    return {
        "site": {"slug": g.slug, "name": g.name, "short": g.short, "place": g.place,
                 "z_min": round(float(zg.min()), -1), "z_max": round(float(zg.max()), -1),
                 "start_year": m.data.site.start_year, "period_end": period[1], "today": today,
                 "recent_warming": round(float(hist.recent_warming), 1),
                 "measured_since": g.measured_since,
                 "surveys": sorted(int(y) for y in m.data.observed) if g.station_story else [],
                 "village": g.weather_place, "how_know": _how_know(m)},
        "data_note": g.data_note,
        "lost_pct": round(100 * (v0 - v_now) / v0),
        "lost_range": list(g.lost_range) if g.lost_range else None,
        "precip_note": g.precip_note,
        "stats": [
            stat(f"Ice in {period[0]}", million_m3(v0), help=f"About {v0 / POOL_M3:,.0f} Olympic swimming pools."),
            stat(f"Ice at the end of {today}", million_m3(v_now), f"{100 * (v_now - v0) / v0:+.0f} %", "loss",
                 f"About {v_now / POOL_M3:,.0f} Olympic swimming pools."),
            stat("Change in snowline height", f"{ela_now - ela_then:+.0f} m", "higher up the mountain", "neutral",
                 f"Average {period[0]}–{period[1]}: {ela_then:,.0f} m. Average {today - 9}–{today}: {ela_now:,.0f} m. "
                 "Above the snowline a glacier gains snow each year; below it, it loses ice."),
            stat(f"{g.weather_place} got warmer", f"{hist.recent_warming:+.1f} °C", None, "neutral",
                 f"Average temperature {today - 9}–{today} compared with {period[0]}–{period[1]}."),
        ],
        "radar": [{"year": y, "measured_million_m3": round(v * 1000), "model_million_m3": round(hist.result.volume[y - period[0]] / 1e6)}
                  for y, v, _, _ in measured],
        "volume_figure": fig_json(viz.volume_story(hist.result.to_frame(), {}, {}, measured, today=today)),
    }


def _scene(m: Model, frames: list, run, first_year: int, when: str) -> dict:
    """The 3D view's numbers (drawn in the browser with three.js). The snowline is a 5-year running mean, so the
    snow on the mountain moves smoothly instead of jumping with each year's weather. Each frame is the ice at the
    start of a year; the last one closes the last year of weather, so its own (repeated) snowline is left out."""
    years = np.asarray(run.years, dtype=float)[:-1] + first_year
    ela = np.asarray(run.ela, dtype=float)[:-1]
    ok = np.isfinite(ela)
    ela = np.convolve(np.where(ok, ela, 0), np.ones(5), "same") / np.maximum(np.convolve(ok, np.ones(5), "same"), 1)
    snow = np.interp([float(label) for label, _ in frames], years[ok], ela[ok]) if ok.any() else None
    scene = viz.glacier_scene(m.data.grid, m.data.bed, frames, m.data.mask, name=m.glacier.name,
                              snowlines=None if snow is None else snow.tolist())
    scene["kind"] = "glacier3d"
    scene["when"] = when  # which moment of the year on the label the ice belongs to
    scene["slug"] = m.glacier.slug
    scene["ground"] = m.glacier.ground
    relief = getattr(m, "relief", None)  # bundles built before the finer terrain have none
    if relief is not None:
        scene["relief"] = _scene_relief(relief, scene["crop"], scene["nx"], scene["ny"])
    return scene


@lru_cache(maxsize=8)
def _past_3d(slug: str = DEFAULT_GLACIER) -> dict:
    m = model(slug)
    start = m.hist.result.scenario.start_year
    frames = [(str(int(round(y)) + start), h) for y, h in zip(m.hist.result.snapshot_years, m.hist.result.snapshots)]
    frames = frames[::2] + ([frames[-1]] if (len(frames) - 1) % 2 else [])
    return _scene(m, frames, m.hist.result, start, "Start of the year")


def past_3d(slug: str | None = None) -> dict:
    return _past_3d(glacier(slug).slug)


def presets() -> dict:
    return {"default": DEFAULT_PRESET, "presets": [
        {"name": n, "notes": c.notes, "warming": c.warming, "precip_pct": int(round(100 * c.precip)), "gradual": c.gradual}
        for n, c in PRESETS.items()]}


def future_results(body: FutureIn, slug: str | None = None) -> dict:
    m = model(slug)
    g = m.glacier
    today, zg = m.today, m.heights
    change, run = future(*body.scenario.key(), g.slug)
    _, base_run = future(0.0, 0, True, body.scenario.key()[3], g.slug)
    end_year = body.scenario.key()[3]
    label = change.label()
    kept = {}
    for s in body.kept:
        c, r = future(*s.key(), g.slug)
        kept[c.label() if s.key()[3] == end_year else f"{c.label()} (to {s.key()[3]})"] = r
    names = list(kept) + ([label] if label not in kept and label != BASELINE else [])
    colors = viz.assign_colors(names)
    futures = {BASELINE: base_run, **kept}
    if label != BASELINE:
        futures[label] = run

    lead = "If today's climate continues" if label == BASELINE else f"With **{label}**"
    sc = run.scenario
    z = np.arange(g.smb_range[0], g.smb_range[1] + 1.0, 10.0)
    end_label = f"{label}, {end_year}"
    profiles = {f"Today ({today})": annual_smb(z, m.hist.present_climate),
                end_label: annual_smb(z, m.hist.present_climate, sc.temp_delta(sc.years), sc.precip_factor(sc.years))}
    return {
        "label": label,
        "is_baseline": label == BASELINE,
        "headline": f"{lead}, {g.name} {outcome(run, today, end_year)}.",
        "comparison": None if label == BASELINE else
        f"For comparison: if today's climate simply continues, it {outcome(base_run, today, end_year)} (dashed line).",
        "stats": [
            stat(f"Ice left in {end_year}", f"{run.volume_remaining_pct:.0f} %", None,
                 "loss" if run.volume_remaining_pct < 100 else "gain", f"Compared with the end of {today}."),
            stat(f"Area in {end_year}", f"{run.area[-1] / 1e6:.2f} km²", f"{(run.area[-1] - run.area[0]) / 1e6:+.2f} km²",
                 "loss" if run.area[-1] < run.area[0] else "gain"),
            stat(f"Snowline in {end_year}", f"{run.ela[-1]:,.0f} m", f"{run.ela[-1] - run.ela[0]:+.0f} m",
                 "loss" if run.ela[-1] > run.ela[0] else "gain",
                 f"The top of the glacier is at about {zg.max():,.0f} m. If the snowline rises above it, the glacier "
                 "can no longer gain ice anywhere."),
            stat("Glacier gone by", f"{today + run.year_vanished:.0f}" if run.year_vanished is not None else "still there",
                 None, "loss" if run.year_vanished is not None else "neutral"),
        ],
        "colors": colors,
        "volume_figure": fig_json(viz.volume_story(m.hist.result.to_frame(), {n: r.to_frame() for n, r in futures.items()},
                                                   colors, m.measured_points(), baseline=BASELINE, today=today)),
        "table": [{"scenario": n, "ice_left_pct": round(r.volume_remaining_pct), "end_year": int(today + r.years[-1]),
                   "area_km2": round(r.area[-1] / 1e6, 2), "snowline_rise_m": round(r.ela[-1] - r.ela[0]),
                   "gone_by": None if r.year_vanished is None else int(today + r.year_vanished),
                   "color": viz.INK if n == BASELINE else colors.get(n)}
                  for n, r in futures.items()],
        "series": [series(n, r, today) for n, r in futures.items()],
        "smb_figure": fig_json(viz.smb_profile(z, profiles, {f"Today ({today})": viz.INK,
                                                             end_label: colors.get(label, viz.CATEGORICAL[0])},
                                               (float(zg.min()), float(zg.max())))),
        "snapshot_years": [int(today + round(y)) for y in run.snapshot_years],
    }


@lru_cache(maxsize=32)
def _future_3d(key: tuple, slug: str = DEFAULT_GLACIER) -> dict:
    m = model(slug)
    _, run = future(*key, slug)
    frames = [(str(int(round(y)) + m.today), h) for y, h in zip(run.snapshot_years, run.snapshots)]
    return _scene(m, frames, run, m.today, "End of the year")


def future_3d(scenario: ScenarioIn, slug: str | None = None) -> dict:
    return _future_3d(scenario.key(), glacier(slug).slug)


def future_maps(year: int, scenario: ScenarioIn, slug: str | None = None) -> dict:
    m = model(slug)
    _, run = future(*scenario.key(), m.glacier.slug)
    years = [int(m.today + round(y)) for y in run.snapshot_years]
    year = min(years, key=lambda y: abs(y - year))
    h = run.snapshots[years.index(year)]
    dh = np.where((h >= 1) | (m.hist.present_thickness >= 1), h - m.hist.present_thickness, np.nan)
    return {
        "year": year,
        "thickness_figure": fig_json(viz.field_map(m.data.grid, np.where(h >= 1, h, np.nan), f"Ice thickness in {year}",
                                                   "m", viz.ICE_RAMP, 0, float(m.data.thickness.max()), m.data.mask)),
        "change_figure": fig_json(viz.dh_map(m.data.grid, dh, f"Change since {m.today} (m)", contour_mask=m.data.mask)),
    }


@lru_cache(maxsize=1)
def _stations() -> dict:
    return {s.name: load_aws(s) for s in STATIONS if s.available()}


@lru_cache(maxsize=1)
def _uncorrected_record():
    return load_record(correct_seasons_to_station=False)


def station_summary(hist: HistoryRun, record, stations: dict) -> dict:
    """Model-minus-thermometer statistics for the weather-station check. Only means, never station data, so the
    deploy bundle can carry them (ICIMOD's download terms don't allow passing the data on)."""
    compared = {n: station_comparison(hist, record, r, reanalysis=_uncorrected_record()).dropna(subset=["station_t_c"])
                for n, r in stations.items()}

    def warmer(rows) -> float:
        return float((rows["model_t_c"] - rows["station_t_c"]).mean())

    def monsoon(rows):
        return rows[rows.index.month.isin([6, 7, 8, 9])]

    heights = {s.name: f"{s.elevation:.0f} m" if not s.moves else f"{s.elevation:.0f}/{s.moves[-1][1]:.0f} m"
               for s in STATIONS}
    bc = compared.get(YALA_BASE_CAMP.name)
    on_ice = None
    if YALA_GLACIER.name in stations and YALA_BASE_CAMP.name in stations:
        rates = lapse_rates(stations[YALA_BASE_CAMP.name], stations[YALA_GLACIER.name])
        on_ice = float((rates["t_low"] - rates["t_high"]).mean())
    return {
        "bias": [{"station": f"{n} ({heights[n]})", "year": warmer(c), "monsoon": warmer(monsoon(c))}
                 for n, c in compared.items()],
        "base_camp": None if bc is None else {"year": warmer(bc), "monsoon": warmer(monsoon(bc)), "months": len(bc)},
        "on_ice_colder": on_ice,
    }


@lru_cache(maxsize=1)
def _file_station_summary() -> dict | None:
    stations = _stations()
    m = model(DEFAULT_GLACIER)
    return station_summary(m.hist, m.record, stations) if stations else None


GRADING_TEXT = ("**Matches** = inside the measurement's stated uncertainty (or within 10 % if none is given); "
                "**close** = within 25 %; **off** = further away. Snowlines are heights, where a percentage means "
                "little, so there **close** = within 100 m of the measured range.")


def trust_intro_satellite(rc: pd.DataFrame, period: tuple[int, int], source: str) -> str:
    """For a glacier tuned to a satellite average instead of survey maps (Rikha Samba)."""
    inside = int(sum(1 for r in rc.itertuples() if r.kind == "mass_balance"))
    return (f"A model is only useful if it matches reality. We tuned this one with **a single number**: the glacier's "
            f"average yearly ice loss from {period[0]} to {period[1]}, measured from satellites ({source}). Then we "
            f"compared it with **{len(rc)} published measurements**: radar, stakes, snowlines and satellite images. "
            + ("The model never saw them, but they are not all fresh tests. The stake average and the snowlines come from "
               "the same years as the tuning, so once the total ice loss is right they can't be far off. " if inside else "") +
            f"How deep the ice is, how large the glacier is and how melt grows down the tongue are the harder tests.")


def trust_intro(rc: pd.DataFrame, period: tuple[int, int]) -> str:
    """What the model was tuned on and what it is checked against. The survey-map rows split the tuning period, so
    they test the timing, not the total: only the other rows are data the model never saw. (Same text in the lab.)"""
    maps = int((rc["kind"] == "geodetic").sum())
    return (f"A model is only useful if it matches reality. We tuned this one with **a single number**: the average "
            f"thinning from {period[0]} to {period[1]} seen in the survey maps. Then we compared it with "
            f"**{len(rc)} measurements**. Of these, {maps} split that same thinning into shorter periods, to test whether "
            f"the model gets the *timing* right. The other **{len(rc) - maps}** (radar, stakes and satellite images) "
            f"are measurements it never saw.")


def reality(slug: str | None = None) -> dict:
    m = model(slug)
    g = m.glacier
    data, hist, period, record = m.data, m.hist, m.period, m.record
    rc = reality_check(data, hist)
    counts = rc["grade"].value_counts()
    struggles = rc[(rc["grade"] != "matches") & (rc["why_off"] != "")].drop_duplicates("why_off")
    goal = data.site.calibration_target
    out = {
        "data_note": g.data_note,
        "intro": trust_intro(rc, period) if goal is None else trust_intro_satellite(rc, period, goal.source.split(", doi:")[0]),
        "counts": {g: int(counts.get(g, 0)) for g in ("matches", "close", "off")},
        "rows": [{"question": r.question, "measured": r.measured, "model": r.model, "grade": r.grade, "source": r.source}
                 for r in rc.itertuples()],
        "assumptions": [{"what": w, "label": label, "text": t} for w, label, t in g.assumptions],
        "struggles": [{"question": r.question, "why": r.why_off} for r in struggles.itertuples()],
    }

    ymb = yearly_mass_balance(hist, dict(data.site.yearly_mass_balance))
    if len(ymb):
        within = int((abs(ymb["model"] - ymb["measured"]) <= ymb["uncertainty"]).sum())
        out["yearly"] = {
            "figure": fig_json(viz.yearly_mass_balance_chart(ymb)),
            "text": f"Since 2011, scientists have measured how much ice {g.short} gains or loses each year using stakes drilled "
                    f"into the ice. The model gets the **average** about right, partly because it was tuned to the ice loss, "
                    f"but only {within} of {len(ymb)} single years {'falls' if within == 1 else 'fall'} inside the "
                    f"measurement's error bar. **Don't use it for single years.** One big reason: it turns each year's weather into one number, how "
                    f"much warmer or colder the whole year was, so a mild winter counts like a hot summer. The weather "
                    f"also comes from a computer reconstruction, not a station on the glacier. That's why its future runs "
                    f"are \"what if\" experiments, not forecasts."}

    if not g.station_story:
        return _reality_open_data(m, out, rc)
    tuning = hist.climate.t_annual_ref - ClimateParams.from_record(record, *period).t_annual_ref
    fix = dict(zip(MONTH_NAMES, AWS_MINUS_ERA5LAND))
    lapse_by_month = dict(zip(MONTH_NAMES, KYANJIN_TO_BASE_CAMP_LAPSE))
    gentlest, steepest = min(lapse_by_month, key=lapse_by_month.get), max(lapse_by_month, key=lapse_by_month.get)
    full_name = dict(zip(MONTH_NAMES, calendar.month_name[1:]))
    tuning_text = (f"only had to change the temperature by **{tuning:+.2f} °C**: the model's weather and the real "
                   f"thermometers agree almost without tuning. That is a good sign that its melt rule is sensible, on average."
                   if abs(tuning) < 0.3 else f"had to change the temperature by **{tuning:+.1f} °C**.")
    weather = [
        f"The computer reconstruction of the weather (the *reanalysis*) gets the seasons wrong at Kyanjin: its winters "
        f"are 2–3 °C too cold. So we corrected every month to match the Kyanjing weather station on average "
        f"(January {fix['Jan']:+.1f} °C, July {fix['Jul']:+.1f} °C).",
        f"To get from the village up to the glacier, the model also needs to know how fast the air cools as you climb. "
        f"We measured that too, month by month, between the Kyanjing station and the Yala Base Camp station "
        f"{YALA_BASE_CAMP.elevation - KYANJING.elevation:,.0f} m higher: from {lapse_by_month[gentlest]:.1f} °C per km "
        f"in {full_name[gentlest]} to {lapse_by_month[steepest]:.1f} °C per km in {full_name[steepest]}. In the monsoon "
        f"the air is moist, and rising moist air releases heat as its water vapour condenses, so it cools more slowly. "
        f"With the measured seasons and cooling, tuning the model to the ice loss {tuning_text}",
    ]
    summary = m.stations if m.stations is not None else _file_station_summary()
    if summary:
        out["station_figure"] = fig_json(viz.station_bias_chart(pd.DataFrame(summary["bias"])))
        bc = summary["base_camp"]
        if bc:
            weather.append(
                f"**At Yala Base Camp** ({YALA_BASE_CAMP.elevation:.0f} m, on rock beside the glacier) the model's air is "
                f"{bc['year']:+.1f} °C away from the thermometer over the year and {bc['monsoon']:+.1f} °C in the "
                f"monsoon, when Yala melts, over {bc['months']} months. (Base Camp also helped set the cooling rate, so this "
                f"mostly checks that the pieces fit together.)")
        if summary["on_ice_colder"] is not None:
            weather.append(
                f"**On the glacier itself** the air is {summary['on_ice_colder']:.1f} °C colder than at "
                f"Base Camp, although the station is only about 200–240 m higher. The ice chills the air just above it, "
                f"like the air above a block of ice in a cool box. The model's temperatures describe the air *away* from "
                f"the ice (like at Kyanjin and Base Camp), and its melt rule was set up for that.")
    else:
        weather.append(f"ICIMOD shares the hourly station records for free after registering (Kyanjing "
                       f"doi:{KYANJIN.data_doi}). We haven't yet confirmed that we may pass the data on, so they aren't "
                       f"included here.")
    out["weather"] = weather

    last = max(hist.comparisons)
    out["bands_figure"] = fig_json(viz.band_comparison(hist.comparisons[last], f"{period[0]} → {last}: change at each height"))
    raw = ClimateParams.from_record(record, *period).t_annual_ref
    out["method"] = {
        "grading": GRADING_TEXT,
        "tuning": f"The weather-record temperature (already corrected to the Kyanjing station's seasons) was raised by "
                  f"{hist.climate.t_annual_ref - raw:+.2f} °C so that the model's {period[0]}–{period[1]} average thinning "
                  f"equals the measured {hist.target_rate:.2f} m per year.",
        "sources": list(dict.fromkeys(rc["source"])),
        "notes": list(data.notes),
    }
    return out


def _reality_open_data(m: Model, out: dict, rc: pd.DataFrame) -> dict:
    """The rest of the trust page for a glacier without the Langtang station story: what the weather is and what is
    borrowed, how the model was tuned, and what open data would make it better."""
    g, data, hist, period, record = m.glacier, m.data, m.hist, m.period, m.record
    goal = data.site.calibration_target
    raw = ClimateParams.from_record(record, *period).t_annual_ref
    out["weather"] = [
        f"There is no open weather record for {g.weather_place}. The model uses a computer reconstruction of the "
        f"weather (the *reanalysis*) for the height of the weather station near the glacier. Nobody has yet been able "
        f"to correct it against that station, because its records are not openly shared.",
        "How fast the air cools as you climb was never measured here either, so the model borrows the rates measured in "
        "Langtang, as the scientists who study this glacier also did.",
        "The amount of rain and snow is set by **one year** of measurements in the valley (about 450 mm from October "
        "1998 to September 1999). One year can be wetter or drier than usual.",
        "**Going further back** is a harder test. With the weather of 1974–1994, before its tuning years, the model loses "
        "about 0.3 m of water a year. Surveys of the real glacier found 0.57 m (as reported by Gilbert et al. 2020). So it "
        "gets that earlier period about half right.",
    ]
    out["open_data"] = {
        "text": "Three things that already exist would make this glacier's model much better, if they were openly "
                "available: the weather station's records, the stake measurements at each height, and the raw radar "
                "survey of the ice.",
        "link": OPEN_DATA_URL,
    }
    last = max(hist.comparisons) if hist.comparisons else None
    if last is not None:
        out["bands_figure"] = fig_json(viz.band_comparison(hist.comparisons[last], f"{period[0]} → {last}: change at each height"))
    out["method"] = {
        "grading": GRADING_TEXT,
        "tuning": (f"The weather-record temperature was raised by {hist.climate.t_annual_ref - raw:+.2f} °C so that the "
                   f"model's {period[0]}–{period[1]} average mass balance equals the satellite value of "
                   f"{goal.value:+.2f} ± {goal.uncertainty:.2f} m water equivalent per year." if goal is not None else
                   f"The weather-record temperature was raised by {hist.climate.t_annual_ref - raw:+.2f} °C to match the "
                   f"measured thinning."),
        "sources": list(dict.fromkeys(rc["source"])),
        "notes": [NOTE_IN_WORDS.get(n, n) for n in data.notes],
    }
    return out


NOTE_IN_WORDS = {  # SiteData.notes are written for the code; these two need plain words
    "2000 surface: open DEM 'srtm'.": "The ice surface in 2000: height map from the Space Shuttle radar mission (SRTM), "
                                      "which is free to use.",
    "2013 surface: open DEM 'copernicus'.": "The land around the glacier: Copernicus GLO-30 height map (satellite radar, "
                                            "2011–2015).",
    "Glacier outline: rikha_samba_rgi60.": "Glacier outline: Randolph Glacier Inventory 6.0, RGI60-15.04847.",
}


def _precip_stat(g: Glacier, clim: pd.DataFrame) -> str:
    return f"{g.precip_mm if g.precip_mm is not None else clim['p_mm'].sum():.0f} mm"


@lru_cache(maxsize=8)
def _learn(slug: str = DEFAULT_GLACIER) -> dict:
    m = model(slug)
    g, record = m.glacier, m.record
    annual, trend_start = record.annual(), 1981
    clim = record.climatology(1981, 2010)
    html = markdown.markdown((g.explainer_note + "\n\n" if g.explainer_note else "") + EXPLAINER.read_text(encoding="utf-8"),
                             extensions=["tables"])
    return {
        "explainer_html": html,
        "climate": {
            "intro": f"Glaciers respond to **temperature** (melting) and **precipitation** (snowfall). This is the climate "
                     f"at **{g.weather_place}** ({record.elevation:.0f} m), below {g.name}, from "
                     f"{record.first_year} to {record.last_year}.",
            "stats": [
                stat(f"Warming {trend_start}–{record.last_year}",
                     f"{record.trend(trend_start, record.last_year):+.2f} °C", "per decade"),
                stat("Average precipitation", _precip_stat(g, clim), "per year"),
                stat("Falls in the monsoon (Jun–Sep)",
                     f"{clim['p_mm'].loc[[6, 7, 8, 9]].sum() / clim['p_mm'].sum():.0%}"),
            ],
            "annual_figure": fig_json(viz.climate_annual_chart(annual, trend_start, record.last_year,
                                                               record.trend(trend_start, record.last_year))),
            "monthly_figure": fig_json(viz.climate_monthly_chart(clim, MONTH_NAMES)),
            "sources": list(record.sources),
        },
    }


def learn(slug: str | None = None) -> dict:
    out = dict(_learn(glacier(slug).slug))
    out["data_note"] = glacier(slug).data_note
    return out


def warm_up() -> None:
    """Build the glacier, then pre-compute what a class asks for first: every climate idea, a sweep of the temperature
    slider, the 3D history and the reality check. ~1 s per run; afterwards these answer instantly."""
    try:
        model()
        for c in PRESETS.values():
            future(round(c.warming, 1), int(round(100 * c.precip)), c.gradual, 2100)
        for g in GLACIERS.values():  # the other glaciers too, when their data are here
            if g.slug != DEFAULT_GLACIER and glacier_available(g.slug):
                model(g.slug)
                _past_3d(g.slug)
        _past_3d()
        reality()
        _learn()
        for w in (0.5, 1.0, 2.5, 3.0, 3.5, 5.0):
            future(w, 0, True, 2100)
        log.info("Warm-up finished")
    except Exception:  # never take the server down; requests will compute on demand
        log.exception("Warm-up failed")

