"""Field measurements a glacier model can be checked against.

Every ``Measurement`` is a number someone measured, with its source. ``validation.reality_check``
computes the model's equivalent and grades the match. The model is *calibrated* on one
number only (the average DEM thinning over the calibration period); every measurement
here is an independent test. A site without usable repeat DEMs (Rikha Samba) is calibrated on a
``MassBalanceTarget`` instead, a satellite-measured average mass balance; a measurement that falls inside
that target's period is then only partly independent of the tuning.

Grading rule (shown to students in the app):
- inside the stated uncertainty or range, or within 10 % when the source states none -> "matches"
- otherwise within 25 % of the measured value                                       -> "close"
- otherwise                                                                         -> "off"
A snowline is a height above sea level, so a percentage says nothing about it (25 % of 5800 m is 1450 m). For
heights, "close" means within ``HEIGHT_CLOSE_M`` metres of the measured range, and anything further is "off".
"""

from __future__ import annotations

from dataclasses import dataclass


HEIGHT_CLOSE_M = 100.0  # about what half a degree of warming does to the snowline


@dataclass(frozen=True)
class Measurement:
    what: str  # student-facing question, e.g. "How much ice was there in 2009?"
    kind: str  # how the model value is computed (see validation.MODEL_VALUES)
    value: float  # the measured value (or a range midpoint, see low/high)
    unit: str
    source: str  # short citation
    params: tuple = ()  # (key, value) pairs for the model calculation, e.g. (("year", 2009),)
    uncertainty: float | None = None  # ± stated by the source
    low: float | None = None  # a measured range (both ends), when the source gives one instead of ±
    high: float | None = None  # also used alone for an upper bound (then grading uses the 10 % rule)
    shown_as: str = ""  # how to print the measured value, if not just value + unit
    why_off: str = ""  # plain-language reason, shown when the model doesn't match

    @property
    def accepted(self) -> tuple[float, float] | None:
        if self.low is not None and self.high is not None:
            return self.low, self.high
        if self.uncertainty is not None:
            return self.value - self.uncertainty, self.value + self.uncertainty
        return None

    def grade(self, model: float) -> str:
        rng = self.accepted
        inside = rng[0] <= model <= rng[1] if rng is not None else abs(model - self.value) <= 0.10 * abs(self.value)
        if inside:
            return "matches"
        if self.kind == "ela":
            low, high = rng if rng is not None else (self.value, self.value)
            return "close" if low - HEIGHT_CLOSE_M <= model <= high + HEIGHT_CLOSE_M else "off"
        if abs(model - self.value) <= 0.25 * abs(self.value):
            return "close"
        return "off"


@dataclass(frozen=True)
class MassBalanceTarget:
    """A glacier-wide average mass balance the model is tuned to, for sites without usable repeat DEMs."""

    value: float  # m w.e. per year
    uncertainty: float
    first_year: int  # Jan 1 of first_year ...
    end_year: int  # ... to Jan 1 of end_year (the period's end, as for a DEM date)
    source: str


SUGIYAMA_2013 = ("Sugiyama et al. (2013), Annals of Glaciology 54(64), doi:10.3189/2013AoG64A111: "
                 "radar ice thickness and GPS survey, Oct-Nov 2009")
STUMM_2021 = ("Stumm et al. (2021), Earth System Science Data 13, 3791-3818, doi:10.5194/essd-13-3791-2021: "
              "ICIMOD stake measurements 2011-2017")

YALA_MEASUREMENTS: tuple[Measurement, ...] = (
    Measurement(
        "How much ice was in the glacier in 2009?", "volume", 0.061, "km³", SUGIYAMA_2013,
        params=(("year", 2009),), high=0.066, shown_as="0.061 km³ (upper bound 0.066)",
    ),
    Measurement(
        "How thick was the lower glacier (5120–5300 m) in 1982?", "centre_thickness", 60.0, "m", SUGIYAMA_2013,
        params=(("year", 1982), ("z_low", 5120.0), ("z_high", 5300.0)),
    ),
    Measurement(
        "… and in 1996?", "centre_thickness", 45.0, "m", SUGIYAMA_2013,
        params=(("year", 1996), ("z_low", 5120.0), ("z_high", 5300.0)),
    ),
    Measurement(
        "… and in 2009, measured with radar?", "centre_thickness", 31.0, "m", SUGIYAMA_2013,
        params=(("year", 2009), ("z_low", 5120.0), ("z_high", 5300.0)),
        uncertainty=1.5 + 0.02 * 31.0,  # stated radar error: 1.5 m + 2 % of the thickness
    ),
    Measurement(
        "Average yearly mass balance 2011–2017", "mass_balance", -0.80, "m w.e./yr", STUMM_2021,
        params=(("first", 2012), ("last", 2017)), uncertainty=0.28,
        # Hydrological years Nov 2011-Nov 2017 ≈ model calendar years 2012-2017.
    ),
    Measurement(
        "Average snowline (ELA) 2011–2017", "ela", 5449.0, "m", STUMM_2021,
        params=(("first", 2012), ("last", 2017)), low=5380.0, high=5518.0,
        shown_as="between 5380 and 5518 m",
    ),
    Measurement(
        "How fast melting increases going down the glacier (near the snowline)", "smb_gradient", 1.04,
        "m w.e. per 100 m", STUMM_2021, params=(("first", 2012), ("last", 2017)), uncertainty=0.12,
        why_off="The model's melt depends on air temperature only. Strong Himalayan sunshine on the dark tongue "
                "adds melt that the air temperature doesn't show, so real melt rises faster toward the snout.",
    ),
    Measurement(
        "Glacier area in 2006 (satellite image)", "area", 1.82, "km²", SUGIYAMA_2013,
        params=(("year", 2006),),
        why_off="The model starts from the 2000 inventory outline, which includes steep snowy slopes that other "
                "maps leave out, and it counts any ice thicker than 1 m as glacier. Thin ice at the edges lingers.",
    ),
    Measurement(
        "Glacier area in 2012 (satellite image)", "area", 1.61, "km²", STUMM_2021,
        params=(("year", 2012),),
        why_off="Same reason as for 2006: the model's glacier edge is drawn differently from the satellite maps.",
    ),
)

# Yearly glacier-wide mass balance (m w.e.) with uncertainty, Stumm et al. (2021), Table 2 / Sect. 4.1.
# Keyed by the calendar year in which each Nov-Nov hydrological year ends.
YALA_YEARLY_MASS_BALANCE: dict[int, tuple[float, float]] = {
    2012: (-0.86, 0.40),
    2013: (-0.01, 0.29),
    2014: (-0.61, 0.27),
    2015: (-1.18, 0.26),
    2016: (-0.61, 0.23),
    2017: (-1.54, 0.20),
}


# ---------------------------------------------------------------- Rikha Samba (Hidden Valley, Mustang)

HUGONNET_2021 = ("Hugonnet et al. (2021), Nature 592, 726-731, doi:10.1038/s41586-021-03436-z: glacier-wide mass "
                 "balance of RGI60-15.04847 from repeat satellite DEMs, 2000-2020 (91 % of the area measured)")
GURUNG_2023 = ("Gurung et al. (2023), Journal of Glaciology 69(276), 723-736, doi:10.1017/jog.2022.93: "
               "ICIMOD stake measurements and Landsat outline")
GILBERT_2020 = ("Gilbert et al. (2020), The Cryosphere 14, 1273-1288, doi:10.5194/tc-14-1273-2020: "
                "ground-penetrating radar survey 2015")

# Tuning target: Rikha Samba has no repeat DEMs that HimSim can use (SRTM minus Copernicus is not reliable here).
RIKHA_SAMBA_TARGET = MassBalanceTarget(-0.44, 0.14, 2000, 2020, HUGONNET_2021)

RIKHA_SAMBA_MEASUREMENTS: tuple[Measurement, ...] = (
    Measurement(
        "How thick was the ice at its thickest, measured with radar in 2015?", "max_thickness", 178.0, "m",
        GILBERT_2020 + " (also in Stumm et al. 2021)",
        params=(("year", 2015),), uncertainty=2.0,
        why_off="The model has no radar map of the bed. It estimates the starting thickness from the surface slope, "
                "so its deepest point can be in the wrong place or have the wrong depth.",
    ),
    Measurement(
        "Average yearly mass balance 2011–2017", "mass_balance", -0.39, "m w.e./yr", STUMM_2021,
        params=(("first", 2012), ("last", 2017)), uncertainty=0.32,
        # Autumn-to-autumn hydrological years 2011/12-2016/17 ≈ model calendar years 2012-2017.
        # Inside the 2000-2020 tuning period, so only partly independent.
    ),
    Measurement(
        "Average snowline (ELA) 2011–2017", "ela", 5798.0, "m", STUMM_2021,
        params=(("first", 2012), ("last", 2017)), low=5724.0, high=5872.0,
        shown_as="between 5724 and 5872 m",
    ),
    Measurement(
        "Average snowline (ELA) 2011–2021", "ela", 5829.0, "m", GURUNG_2023,
        params=(("first", 2012), ("last", 2021)), uncertainty=54.0,
    ),
    Measurement(
        "How fast melting increases going down the glacier, near the snowline", "smb_gradient", 0.36,
        "m w.e. per 100 m", STUMM_2021, params=(("first", 2012), ("last", 2017)),
    ),
    Measurement(
        "… and on the lowest part of the glacier (the tongue)", "smb_gradient_band", 1.48,
        "m w.e. per 100 m", STUMM_2021, params=(("first", 2012), ("last", 2017), ("z_low", 5400.0), ("z_high", 5600.0)),
        uncertainty=0.25,
        # Stumm et al. give the mean and the standard deviation between years for "the lower ablation area"; the
        # 5400-5600 m band is HimSim's reading of that (the glacier's lowest 200 m).
        why_off="On the real tongue, melt grows much faster on the way down than in the model. The model's melt depends "
                "on air temperature only, so it misses the extra sunshine that dark, bare ice soaks up.",
    ),
    Measurement(
        "Glacier area in 2010 (satellite image)", "area", 5.7, "km²", STUMM_2021,
        params=(("year", 2010),),
        why_off="The model starts from the 2000 inventory outline (6.50 km²), which includes steep snowy slopes "
                "that the stake team's maps leave out, and it counts any ice thicker than 1 m as glacier.",
    ),
    Measurement(
        "Glacier area in 2020 (satellite image)", "area", 5.62, "km²", GURUNG_2023,
        params=(("year", 2020),),
        why_off="The model starts from the 2000 inventory outline (6.50 km²), which includes steep snowy slopes "
                "that the stake team's maps leave out (they give 5.7 km²), and it counts any ice thicker than 1 m "
                "as glacier.",
    ),
)

# Yearly glacier-wide mass balance (m w.e.) with uncertainty, keyed by the calendar year in which each
# autumn-to-autumn hydrological year ends. 2012-2017: Stumm et al. (2021); 2018-2019: Gurung et al. (2023).
RIKHA_SAMBA_YEARLY_MASS_BALANCE: dict[int, tuple[float, float]] = {
    2012: (-0.72, 0.34),
    2013: (0.12, 0.32),
    2014: (-0.55, 0.34),
    2015: (-0.63, 0.35),
    2016: (-0.33, 0.27),
    2017: (-0.23, 0.31),
    2018: (-0.38, 0.26),
    2019: (-0.26, 0.32),
}
