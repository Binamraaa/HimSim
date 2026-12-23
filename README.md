<div align="center">

# HimSim

**What happens to a Himalayan glacier as the climate warms?**<br>
An interactive glacier simulator for secondary and high-school students, built on real survey maps, real weather
and physics that runs in your browser.

### [▶ Try it live: himsim.binamrabhusal.com.np](https://himsim.binamrabhusal.com.np/)

[![Live site](https://img.shields.io/badge/live-himsim.binamrabhusal.com.np-1F5FA8)](https://himsim.binamrabhusal.com.np/)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-1E2A38)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-1F5FA8)
![Runs in the browser](https://img.shields.io/badge/runs%20in-the%20browser%20(Pyodide)-E07A3F)

<img src="docs/images/demo.gif" alt="Choosing different climates in HimSim and watching Yala Glacier's ice volume to 2100 change" width="800">

</div>

## What it is

Yala Glacier sits at 5,100–5,700 m in the Langtang valley, Nepal, and scientists have measured it for over 40
years. HimSim lets a student:

1. **Meet Yala.** Watch 44 years of the glacier in 3D, from the 1981 survey to today. In the model it has lost
   **63 %** of its ice since 1981.
2. **Change the climate.** Pick warming (−2 to +5 °C), more or less snow, and gradual or sudden change, then see
   the ice to 2100 within about a second. With 2 °C of extra local warming by 2100, the glacier is gone by about
   **2073**. Even if today's climate simply continues, only about **18 %** of today's ice is left in 2100.
3. **Ask "can we trust it?"** The model is tuned with a *single number* (how fast the surface dropped from 1981 to
   2015) and then graded against **11 measurements**: **7 match, 3 are close, 1 is off**. Nine of them (radar,
   stakes, satellite images) it never saw; the other two test whether it gets the *timing* of that drop right. The
   site shows the misses and explains them.

A glacier picker at the top switches every page between **Yala** (the default) and **Rikha Samba** in Mustang's
rain shadow. Rikha Samba runs on much sparser open data than Yala, and the site says so gently, with a link to
[how close its model comes](docs/rikha_samba.md). Adding a glacier is one `GlacierSite` in
`himsim/glacier/sites.py`, a climate record, and one `Glacier` entry in `web/core.py`.

A three-card welcome tour, a **?** on every chart and control, and 12 "Try this" missions (each with a *Show me
where* button, ticking themselves off as students work) turn it into a lesson rather than a dashboard.
No sign-up, no server: the Python model runs inside the browser.

| Watch 44 years go by | Can we trust it? |
|---|---|
| ![3D replay of Yala Glacier and its ice volume since 1981](docs/images/meet-history.png) | ![Scorecard: the model against 11 field measurements](docs/images/trust.png) |

## How it works

```mermaid
flowchart LR
    A["Survey maps (DEMs)<br>1981 · 2007 · 2015"] --> C["Glacier model<br>ice flow + snow and melt"]
    B["66 years of weather<br>reanalysis corrected to<br>3 Langtang weather stations"] --> C
    C --> D["Tune ONE number:<br>1981→2015 thinning"]
    D --> E["Replay 1981 → 2025"]
    E --> F["Your climate<br>2026 → 2100"]
    E --> G["Reality check:<br>11 field measurements"]
```

- **Ice flow:** a 2D *Shallow Ice Approximation* on a 50 m grid. Ice deforms under its own weight, like very thick
  honey, using mass-conserving fluxes on cell faces with an adaptive time step. A test checks it against the
  Halfar analytic ice dome.
- **Snow and melt:** a monthly *degree-day* mass balance with separate melt rates for snow and ice and a snowpack
  that carries over from month to month. Melt factors come from Shea et al. (2015). An optional sunshine-based
  melt rule uses radiation and albedo measured on the glacier.
- **Climate:** ERA5-Land temperature and ERA5 precipitation for Kyanjin (1960–2025). Each calendar month is
  corrected to the Kyanjing weather station, cooling with height is measured station to station, and precipitation
  is scaled to the valley's rain gauge.
- **Validation:** radar ice thickness and volume (Sugiyama et al. 2013), ICIMOD stake mass balance 2011–2017
  (Stumm et al. 2021) and the 1981, 2007 and 2015 survey maps themselves (Sunako et al. 2023). The biggest known misfit is that melt doesn't increase fast
  enough going down the glacier (0.70 vs a measured 1.04 m w.e. per 100 m). The leading suspect is strong
  Himalayan sunshine on the dark tongue, which air temperature alone doesn't show; that is still being
  investigated.
- **In the browser:** the same Python code (NumPy, SciPy, pandas, Plotly) runs on [Pyodide](https://pyodide.org)
  in a web worker. The first visit downloads ~42 MB once (ready in ~20 s); after that each run takes ~1 s. A test
  checks that the browser gives exactly the server's answers.

Every number shown to students traces to a cited source or a documented calculation. The full explainer, written
for 14–18-year-olds, is in [app/how_it_works.md](app/how_it_works.md) and on the site's *Learn more* page.

## Run it yourself

**Just want to use it?** You don't need to install anything: the [live site](https://himsim.binamrabhusal.com.np/)
runs the full model in your browser. Install it on your own computer to change the model, run the tests or open the
teacher lab with every setting. It takes four steps and about 15 minutes, most of it waiting for downloads.

**1. Get the code.** With git: `git clone https://github.com/Binamraaa/HimSim.git` then `cd HimSim`.
Without git: press the green **Code** button on GitHub, choose **Download ZIP**, unzip it and open a terminal in
that folder.

**2. Install Python and the science packages.** Install [Miniforge](https://github.com/conda-forge/miniforge)
(a free Python installer), open its terminal (*Miniforge Prompt* on Windows), go to the HimSim
folder and run:

```bash
conda env create -f environment.yml     # once: Python 3.9 + the exact package versions HimSim was tested with
conda activate himsim                   # every time you open a new terminal
```

**3. Download the glacier maps** (the survey DEMs, about 24 MB):

```bash
python scripts/fetch_yala_dems.py
```

The maps are part of a 1.6 GB dataset on Zenodo (Sunako et al. 2023), but almost all of it is an aerial photo
the model never uses. The script downloads only the three height maps and puts them in `DEM_and_ortho/DEM_and_ortho/`,
where HimSim looks. If your network drops, run it again: it keeps what it already has. If you keep the maps
somewhere else, set `HIMSIM_DATA` to that folder.

**4. Start it:**

```bash
python -m web                                   # student website: open http://127.0.0.1:8600
python -m streamlit run app/streamlit_app.py    # teacher lab with every model setting
```

The first start takes about 15 seconds and needs internet once, to fetch a small piece of a world height map
(Copernicus) for the terrain around the glacier. After that it starts in a second and works offline.

**Check it works** (optional): `python -m pytest` runs 67 tests (ice-flow benchmark, mass conservation, the field
data, the website). About 8 are *skipped* without the weather-station files below (and the website bundle); that is expected.

**The weather-station files (optional).** ICIMOD shares the hourly records of three Langtang weather stations
free after registering ([Kyanjing](https://doi.org/10.26066/RDS.22464),
[Yala Base Camp](https://doi.org/10.26066/RDS.26859), [Yala Glacier](https://doi.org/10.26066/RDS.1972507)).
HimSim does **not** need them to run: the corrections worked out from them are already in the code as monthly
numbers. With them you also see the model-versus-thermometer charts and can run the station tests. Unzip each
download into the HimSim folder as it comes (for example `AWS Yala Glacier/data/AWSYalaGlacier.csv`), or point
`HIMSIM_KYANJING_AWS`, `HIMSIM_YALA_BC_AWS` and `HIMSIM_YALA_GLACIER_AWS` at the three CSV files.
Their older terms forbid copying them without ICIMOD's consent, so please don't share them (git already ignores them).

To build the no-server website yourself: `python scripts/build_static.py` (into `dist/static-site`).

### Use it from Python

```python
from himsim.climate.kyanjin import load_record
from himsim.glacier import ClimateChange, prepare_site, simulate
from himsim.glacier.history import prepare_history
from himsim.glacier.validation import reality_check

data = prepare_site("Yala", dx=50)                  # cached on disk after the first call
history = prepare_history(data, load_record())      # calibrate + replay 1981 -> today
print(reality_check(data, history))                 # model vs independent field measurements
scenario = ClimateChange(warming=2.0, precip=-0.1).scenario(history.present_year, 2100)
run = simulate(data.bed, history.present_thickness, 50, history.present_climate, scenario,
               accumulation_mask=data.mask, ice_domain=data.ice_domain)
print(run.volume_remaining_pct, run.year_vanished)
run.to_frame().to_csv("my_scenario.csv")
```

### Publish the website

`scripts/build_static.py` builds a static site: the page, the `himsim` package, a small deploy bundle (the 50 m
model glacier derived from the survey DEMs, plus weather-station *statistics*, never raw data) and pinned wheels.
`python -m web.bundle` also writes `rikha_samba_bundle.pkl.gz` beside Yala's when
`himsim/climate/data/hidden_valley_monthly.csv` exists (`python scripts/fetch_hidden_valley_climate.py`); without it
the picker shows Rikha Samba greyed out.
Any static host can serve it. The live site is the `gh-pages` branch. `scripts/build_space.py` builds the same app
as a Docker server (FastAPI) instead.

## What's inside

| Path | Contents |
|---|---|
| `himsim/glacier/` | mass balance, SIA ice flow, initial thickness, time stepping, sites, history replay, validation |
| `himsim/climate/` | Kyanjin climate record, ICIMOD weather-station readers and quality control, Open-Meteo client |
| `himsim/grid.py`, `himsim/dem.py` | model grid, DEM reprojection, open DEMs (Copernicus GLO-30, SRTM), geoid conversion |
| `himsim/viz.py` | all Plotly figures, and the numbers for the website's three.js 3D view |
| `web/` | student website: plain HTML/CSS/JS, one logic module (`core.py`) served by FastAPI *or* run in the browser |
| `app/` | Streamlit teacher lab + the "How it works" explainer |
| `tests/` | physics, data and website tests |
| `scripts/` | data builders, site builders, `media/` (screenshots, link-preview card, demo video) |
| `legacy/` | the original 2025 scripts, archived |

What comes next (more Nepali glaciers, uncertainty ensembles, a Nepali-language UI) is in [ROADMAP.md](ROADMAP.md).

## Author

Made by **Binamra Bhusal** ([LinkedIn](https://www.linkedin.com/in/binamra-bhusal-172085175),
[GitHub](https://github.com/Binamraaa)). Corrections from glaciologists and ideas from teachers are very welcome:
please [open an issue](https://github.com/Binamraaa/HimSim/issues). To cite HimSim, use
[CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button).

## Licence

The code is free software under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0-or-later).
You may use, study, share and change it. If you share a modified version, or run one as a website, you must
share its source under the same licence. The data listed below keep their own licences.

## Data credits

- Yala DEMs and orthophotos 1981/2007/2015: Sunako, S., Fujita, K., Izumi, T., Yamaguchi, S., Sakai, A. and
  Kayastha, R. B. (2023), *Up-glacier propagation of surface lowering of Yala Glacier, Langtang Valley, Nepal
  Himalaya*, Journal of Glaciology 69(274), 425–432, doi:10.1017/jog.2022.118; dataset: Zenodo,
  doi:10.5281/zenodo.7412758, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 1981: map from
  ground photogrammetry (Yokoyama 1984; Fujita and Nuimura); 2007: oblique aerial photographs; 2015: UAV survey.
  HimSim converts the heights to EGM2008 and resamples them to its 50 m grid; the website ships only those derived
  grids.
- Glacier outlines: Randolph Glacier Inventory 6.0, RGI60-15.03954 (Yala) and RGI60-15.04847 (Rikha Samba)
  (RGI Consortium 2017, doi:10.7265/N5-RGI-60), via GLIMS.
- Open DEMs: Copernicus GLO-30 (© DLR e.V. 2010–2014 and © Airbus 2014–2018, provided under COPERNICUS by the
  European Union and ESA); SRTMGL1 v3 (NASA/USGS; SRTM data courtesy of the U.S. Geological Survey), via the
  Mapzen/Tilezen terrain tiles on AWS Open Data.
- Field measurements: Sugiyama et al. (2013), doi:10.3189/2013AoG64A111 (radar thickness, volume);
  Stumm et al. (2021), doi:10.5194/essd-13-3791-2021 (ICIMOD stake mass balance 2011–2017).
- Rikha Samba: field data from Fujita et al. (1997), doi:10.3189/S002214300003519X; Fujita et al. (2001),
  Bull. Glaciol. Res. 18, 31–35 (precipitation 1998/99); Gilbert et al. (2020), doi:10.5194/tc-14-1273-2020 (radar
  thickness 2015); Stumm et al. (2021), doi:10.5194/essd-13-3791-2021 and Gurung et al. (2023),
  doi:10.1017/jog.2022.93 (stake mass balance, snowline, area); tuned to Hugonnet et al. (2021),
  doi:10.1038/s41586-021-03436-z. Full references and how close the model comes:
  [docs/rikha_samba.md](docs/rikha_samba.md).
- Climate: ERA5 (Hersbach et al. 2020) and ERA5-Land (Muñoz-Sabater et al. 2021), Copernicus Climate Change Service,
  via Open-Meteo (CC BY 4.0); precipitation scaled to the Kyanjin gauge (Immerzeel et al. 2014; Steiner et al. 2021).
- Weather stations (ICIMOD, Langtang): *Meteorological data from Kyanging automatic weather station* (2016),
  doi:10.26066/RDS.22464; *Meteorological data from Yala Base Camp automatic weather station* (2016),
  doi:10.26066/RDS.26859; *AWS Yala Glacier* (2021), doi:10.26066/RDS.1972507. Kyanjing sets the seasonal temperature
  correction and Kyanjing + Base Camp the monthly lapse rates (12 values each, in the code); all three check the
  model. The raw data are not included in this repository.
- Melt factors: Shea et al. (2015), The Cryosphere 9, 1105–1128, doi:10.5194/tc-9-1105-2015 (snow 5.3, ice
  8.63 mm w.e. °C⁻¹ d⁻¹).
- Sunshine melt rule (optional): Litt et al. (2019), Scientific Reports 9, 5264, doi:10.1038/s41598-019-41657-5
  (Yala factors, Table S4); sunshine, albedo and snow ageing (albedo + snow-depth sensor) from the ICIMOD Yala
  Glacier AWS, snowfall frequency from the Yala Base Camp gauge. Snow-ageing curve: Oerlemans & Knap (1998),
  J. Glaciol. 44(147), 231–238, doi:10.1017/S0022143000002574.
- In the browser: [Pyodide](https://pyodide.org) (MPL-2.0) from the jsDelivr CDN; [Plotly.js](https://plotly.com/javascript/) (MIT); [three.js](https://threejs.org) (MIT) for the 3D glacier, bundled in `web/static/vendor/`.
- 3D ground colours: Copernicus Sentinel-2 true-colour pictures (free and open, "Contains modified Copernicus Sentinel
  data"): the per-pixel median of up to 12 clear October-November pictures from 2019-2024, with cloud, shadow and
  snow hidden (Sentinel-2 scene classification plus a brightness test). Saved by `python scripts/fetch_ground_colours.py`
  into `web/static/ground/`. Without them the 3D view uses natural colours for each region (`ground` in `web/core.py`).
- 3D relief: the fine detail of the ground around the ice comes from Copernicus GLO-30 (credit above), added to the
  model's own heights for the picture only (`display_relief` in `web/core.py`). The snow patches, rock grain and light
  in the 3D view are drawn for looks; the ice, its thickness and the snowline height are the model's.

## Acknowledgements

Development was assisted by Claude (Anthropic), an AI assistant used through Claude Code.
