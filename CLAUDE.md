# CLAUDE.md: HimSim

An interactive glacier simulation for **secondary and high-school students** (researchers may enjoy it too).
Two non-negotiables:
1. **The data stays accurate.** Every number shown to students must trace to a cited source or a documented
   calculation. Never invent climate values, glacier facts or thresholds. If unsure, look it up or ask. Record
   provenance in code (`ClimateRecord.sources`, `SiteData.notes`, module docstrings).
2. **Plain language.** UI text and `app/how_it_works.md` are written for ~14–18-year-olds: explain any term the
   first time (DEM, ELA, mass balance), prefer analogies, keep equations in the "advanced" section.

The owner is also learning the physics: explain *why* when changing physics or numerics.

## Terminology
- **DEM = Digital Elevation Model** (a height map). It is *not* the simulation method.
- Glacier model = **Shallow Ice Approximation (SIA)** flow + monthly **degree-day** mass balance (SMB) with separate
  snow/ice degree-day factors and a monthly snowpack (balance year from 1 October).
- **ELA** = equilibrium-line altitude, shown to students as "snowline".
- The Rasuwa 2026 debris flood is a separate future case study (ROADMAP Phase 3). Out of scope for now.

## Commands
Python env: conda env **himsim** (Miniforge, `C:\Users\ALiEN\miniforge3\envs\himsim\python.exe`, py3.9; science
packages from conda-forge at the `build_space.py` pins, web packages via pip). Run through
`conda run -n himsim --no-capture-output python ...` (or activate it) so GDAL/PROJ data paths are set.
Keep code 3.9-compatible (`from __future__ import annotations`; no `match`).
```bash
python -m pytest                                   # 67 tests, ~40 s once cached; must stay green
python -m web                                      # student website, http://127.0.0.1:8600 (FastAPI + web/static)
python -m streamlit run app/streamlit_app.py       # teacher lab, http://127.0.0.1:8501 (not localhost: a cached app lives there)
python scripts/fetch_kyanjin_climate.py            # rebuild the Kyanjin climate CSV (needs internet)
python scripts/fetch_yala_dems.py                  # the 3 Yala DEMs (~24 MB of the 1.6 GB Zenodo zip, HTTP ranges)
python scripts/build_space.py                      # Hugging Face Space in dist/hf-space (rebuilds web/data bundle)
python scripts/build_static.py                     # static site in dist/static-site: model runs in the browser
python -m http.server 8700 -d dist/static-site     # try the static site at http://127.0.0.1:8700
```
**Static site (the free hosting route, Nov 2026):** `build_static.py` copies `web/static`, sets
`window.HIMSIM_STATIC`, and ships himsim + `web/core.py` + `web/browser.py` + the bundle as a zip plus a slimmed
plotly wheel. `pyworker.js` (a *module* worker: classic `importScripts` of the CDN fails in Chrome) loads Pyodide
314.0.6 (Python 3.14, numpy 2.4, pandas 3.0, scipy 1.18) from jsDelivr. First visit 42 MB (scipy 13.9, plotly
12.1), ready in ~19 s; runs ~0.6–1.3 s. Same answers as the server (`test_in_browser_door_matches_the_server`).
Check it in a real browser after front-end changes (headless Chrome via puppeteer-core works here). Any static host
serves `dist/static-site` (GitHub Pages: keep paths relative). Rebuild after any change to `himsim/` or `web/`.
**Deploying (paused, see ROADMAP):** the public site is built as a Docker app for a Hugging Face Space (Python 3.9,
pinned versions in `build_space.py`, which must match the local env so the bundle unpickles). HF Docker Spaces now
need PRO; the same image runs on any Docker host (Cloud Run, Render) if it listens on the host's port. Rebuild and re-upload after *any* change to `himsim/` or `web/`:
the bundle's history replay must come from the same code that runs the futures. Upload only after the owner says so.
The Space gets the bundle (50 m derived grids: allowed by the DEM owner 3 Nov 2026 and by the dataset's CC BY 4.0 licence) and station **statistics**, never
raw DEMs or ICIMOD files. Test the bundle path locally with `HIMSIM_WEB_BUNDLE=... python -m web` from `dist/hf-space`.
**Shareable media** (`scripts/media/capture.mjs`, puppeteer-core + Chrome; ffmpeg for the MP4/GIF): README images in
`docs/images/`, link-preview card `web/static/social-card.png` (from `scripts/media/card.html`, which hard-codes
"63 % lost 1981→2025" and "+2 °C → gone ~2073"), demo video in `dist/linkedin/`. `index.html` Open Graph tags use the
absolute Pages URL. If a model change moves these numbers, re-capture and update `card.html` and the README.
Headless app check: `tests/test_app.py` (`streamlit.testing.v1.AppTest`). Don't use `st.pills`/`st.segmented_control`:
AppTest in Streamlit 1.42 can't drive them (it breaks every later interaction); use `st.radio(horizontal=...)`.
Prepared sites and history runs are cached on disk in `data/cache/` (`himsim.store.cached`), keyed on the inputs
plus a fingerprint of the package source, so any code change rebuilds them (first load ~10 s, then <1 s).
After replacing DEM files, delete `data/cache/`. 25 m runs are ~6× slower than 50 m.
Network in this environment occasionally drops for a minute; retry before assuming a host is blocked.

## Layout
```
himsim/constants.py           physical constants (SI; time in YEARS)
himsim/grid.py                Grid (north-up, UTM 45N), read_on_grid / coverage_on_grid / fill_gaps (rasterio
                              and pyproj are imported inside functions only, so the model runs without them)
himsim/dem.py                 OPEN_DEMS catalogue, Copernicus GLO-30 reader (+cache), EGM2008 geoid conversion
himsim/store.py               disk cache for prepared sites / history runs (invalidated by code changes)
himsim/climate/record.py      ClimateRecord: monthly T/P series, climatology, anomalies, trend, precip rescaling,
                              per-calendar-month temperature offsets, optional monthly_lapse (°C/m)
himsim/climate/openmeteo.py   Open-Meteo archive API client (ERA5 / ERA5-Land)
himsim/climate/kyanjin.py     KYANJIN facts, load_record() (+ AWS_MINUS_ERA5LAND seasonal correction,
                              KYANJIN_TO_BASE_CAMP_LAPSE monthly lapse rates), load_kyanjing_aws()
himsim/climate/icimod_aws.py  AwsStation registry (Kyanjing, Yala Base Camp, Yala Glacier), read_aws, known faults,
                              aws_monthly (QC), load_aws, lapse_rates, radiation_inputs (SW_in, albedo, daily T spread,
                              snow_ageing fit from albedo + SR50, wet_day_share)
himsim/climate/data/          kyanjin_monthly.csv (versioned; header documents provenance)
himsim/glacier/climate.py     ClimateParams (.from_record), Scenario (+ observed-year replay), ClimateChange + PRESETS
himsim/glacier/smb.py         annual_smb (snowpack: snow melts first, then ice), melt_rates ("ti" degree days or "eti"
                              + sunshine), SmbTable (fast SMB(z) lookup), equilibrium_line_altitude, calibrate_temperature
himsim/glacier/flow.py        FlowParams, sia_fluxes (staggered, active faces, domain), limit_outflow, stable_timestep
himsim/glacier/thickness.py   perfect plasticity (glacier-only smoothing), volume-area scaling, initial_thickness
himsim/glacier/model.py       simulate() -> RunResult
himsim/glacier/sites.py       GlacierSite registry, load_site()/prepare_site() -> SiteData, ice_domain_mask; outlines/
himsim/glacier/observations.py  Measurement (cited field data + grading rule), YALA_MEASUREMENTS, yearly stake balances
himsim/glacier/history.py     calibrate(), historical_scenario(), run_history()/prepare_history() -> HistoryRun
himsim/glacier/validation.py  geodetic_rate, band_comparison, reality_check (model vs every Measurement), yearly_mass_balance
himsim/viz.py                 all Plotly figures + colour roles
web/core.py                     website logic, no server: calls himsim with standard settings and returns numbers,
                                student text and viz.py figures as JSON. Mirrors the lab's wording. Must not import
                                FastAPI, pydantic, rasterio or pyproj (it runs in Pyodide; a test blocks them).
web/api.py                      FastAPI server: routes + input validation only, every answer from web/core.py
web/browser.py                  the same /api/... paths for the in-browser site (pyworker.js calls handle())
web/static/                     index.html, styles.css, app.js: plain JS, no build step; transport.js sends /api calls
                                to the server or to pyworker.js (Pyodide). Plotly.js from the installed plotly package
                                (vendor/plotly.min.js, relative path), so it works offline. The 3D glacier is
                                glacier3d.js (an ES module) on vendor/three.min.js: three.js r188 + OrbitControls,
                                bundled once with esbuild (only the classes glacier3d.js uses; MIT licence beside it).
                                Rebuild only when upgrading three.js. "Clean glacier"
                                palette (bg #F6F8FB, blue #1F5FA8, orange #E07A3F for loss, slate #1E2A38).
                                Phones (≤640 px): `forPhone` in app.js re-lays out the same figures (no toolbar, flat
                                colour bars, full-width 3D, fixed 2D axes so swipes scroll); tables become cards via
                                `data-label`. Check 390 px and 360 px wide after front-end changes.
web/bundle.py                   deploy bundle (Model pickled + gzip): `python -m web.bundle`; `HIMSIM_WEB_BUNDLE` loads it
scripts/build_space.py          assembles dist/hf-space (code + bundle + Dockerfile + Space card)
scripts/build_static.py         assembles dist/static-site (no server; model runs in the browser)
web/static/guide.js             student guide: tips (GUIDE, one entry per `data-guide` hook in index.html) opened by "?"
                                buttons (hover tips opt-in), the 3-card first-visit tour and 12 "Try this" missions that
                                complete from what students do, each with a `show` target for "Show me where".
                                Numbers only from API data (app.js sends `himsim:*` events); progress in localStorage.
app/streamlit_app.py            teacher lab (UI only; no physics). Same 4 steps plus every model setting in the sidebar.
app/how_it_works.md             student explainer; update whenever physics changes, and re-verify its numbers
scripts/                        one-off data builders
legacy/                         archived 2025 scripts: never edit or import
```

## Model pipeline (how a run is built)
1. `load_site`: read DEMs → convert to EGM2008 heights → RGI outline mask → terrain from 2007/2015 DEMs, holes from
   Copernicus → initial thickness → bed = surface − thickness → `ice_domain`.
2. `history.calibrate`: base climate = Kyanjin 1981–2015 climatology (ERA5-Land with each calendar month shifted to
   the Kyanjing AWS 2012–2019 mean, `AWS_MINUS_ERA5LAND`; cooling with height per calendar month as measured
   Kyanjing → Yala Base Camp, `KYANJIN_TO_BASE_CAMP_LAPSE`, assumed to hold above Base Camp too); shift temperature
   so the mean SMB over the
   *actual* 1981–2014 years equals the 1981→2015 geodetic rate.
3. `run_history`: replay observed yearly anomalies 1981→2025 from the 1981 surface. The end state = "today".
4. Future scenarios: start from `present_thickness` with `present_climate` (calibrated + 2016–2025 temperature
   anomaly; precipitation kept at the long-term mean because reanalysis precipitation trends are unreliable).
   Students set a `ClimateChange` (warming °C, precipitation %, gradual-to-2100-then-hold or sudden).
5. `reality_check`: grade the model against the site's `measurements` (never used for tuning).

## Physics & numerics conventions (do not break)
- Units: metres, **years**, SMB in **m ice eq. / yr**. Heights in metres above the **EGM2008 geoid**.
- Arrays `(ny, nx)`, row 0 = north; physics uses index-space differences only.
- SIA flux on **cell faces** (Mahaffy). Never compute divergence with `np.gradient` of cell-centred flux.
- A face is active only if its upstream cell has ice and both cells are in `ice_domain`. Inactive faces carry no
  flux and don't limit the time step. `limit_outflow` before every update keeps H ≥ 0 and conserves mass.
- `accumulation_mask` (glacier outline): new ice forms only inside it. `ice_domain`: glacier + connected terrain
  below snout+50 m. Ice can advance down-valley but can't spill over enclosing ridges.
- Initial-thickness smoothing uses **glacier cells only**; terrain beyond the outline must not affect thickness
  (a test enforces this; the bug it prevents doubled the ice at the glacier top).
- Adaptive time step (`stable_timestep`); never a fixed dt for flow.
- SMB inside `simulate` comes from `SmbTable` (exact SMB on a 2 m elevation axis, interpolated): same physics, ~50× faster.

## Data facts
- Yala DEMs: `DEM_and_ortho/DEM_and_ortho/` (override `HIMSIM_DATA`), **git-ignored**. 1981 = 10 m, 2007 = 2 m
  (wide valley coverage), 2015 = 1 m; nodata −3.4e38; EPSG:32645. `2015Yala_ortho.tif` is 1.6 GB, never read whole.
  **Source (found 4 Dec 2026):** Sunako, Fujita, Izumi, Yamaguchi, Sakai & Kayastha (2023), J. Glaciol. 69(274),
  425–432, doi:10.1017/jog.2022.118; files identical to Zenodo doi:10.5281/zenodo.7412758 (CC BY 4.0, credit required;
  also has dated Yala outlines 1981/2007/2009/2012/2015). 1981 from a ground-photogrammetry map (Yokoyama 1984; Fujita &
  Nuimura), 2007 from 14 oblique photos from a private jet (weakest), 2015 from 519 UAV photos. Credited in the README,
  `how_it_works.md` and the reality-check source of the DEM thinning rows. Locally the files sit in
  `C:/Users/ALiEN/dev/ICE_SHEET_DEM/DEM_and_ortho/DEM_and_ortho` (next to the three ICIMOD AWS folders).
- **Vertical datum (inferred):** Yala DEMs are WGS84-ellipsoidal. On rock they sit 30.0–31.5 m below Copernicus,
  matching the EGM2008 undulation −31.4 m. `load_site` converts them. Producer confirmation still pending.
- Copernicus GLO-30: `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N28_00_E085_00_DEM/...`,
  no login; cached as .npy in `data/cache/` (git-ignored). Geoid grid comes via PROJ network (cdn.proj.org).
- Kyanjin (3862 m): gauge precipitation **867 mm/yr** at 3857 m (Immerzeel et al. 2014, cited in Steiner et al. 2021,
  doi:10.1002/hyp.14189); monsoon share 70–90 %. Raw ERA5 gives ~1800 mm, so precipitation is rescaled to 867 over
  1981–2010. Temperature = ERA5-Land adjusted to 3862 m, seasons corrected to the Kyanjing AWS. ICIMOD AWS data (registration needed): Kyanjing
  doi:10.26066/RDS.22464, Yala Base Camp RDS.26859, Yala Glacier RDS.1972507. Yala glaciological mass balance at WGMS.
- ICIMOD AWS downloads (`icimod_aws.STATIONS`), all **git-ignored**, path overrides `HIMSIM_KYANJING_AWS`,
  `HIMSIM_YALA_BC_AWS`, `HIMSIM_YALA_GLACIER_AWS`. The 2016 terms inside the Kyanjing and Base Camp downloads forbid
  copying without ICIMOD consent; all three RDS pages now say CC BY 4.0 (unresolved). Show statistics only, never data.
  Shared layout: hourly, Nepal time, rows label the hour's *end*, `DATE`+`TIME`, NA.
  - Kyanjing 3862 m (28.21081 N 85.56169 E; the station sheet's 85.68619 E is a typo), 2012-03-22 → 2019-12-31;
    timestamps switch format in 2018; 72 months with ≥80 % temperature. PVOL fails: 0 mm through the 2015/2016
    monsoons, ~⅕ of the bucket (BCON) gain in 2018–19, so precipitation only where PVOL and bucket gain agree (33 months).
  - Yala Base Camp 5090 m, rock, 2012-05-08 → 2019; destroyed by the Gorkha earthquake 25 Apr 2015, rebuilt. Faults in
    `bad_periods`: columns reordered (Kyanjing order) from 2019-11-18 19:00; 13 and 17 Jun 2016 TAIR jumps 3→26 °C with
    RH stuck at 100 %; three precipitation windows flagged in the station sheet.
  - Yala Glacier, on the ice, 5291 m from 2016-05-07, moved to 5330 m on 2018-11-28 (`moves`; `z_m` per month).
    Temperature, radiation, wind only (no gauge). doi:10.26066/RDS.1972507.
- Field data for the reality check (in `observations.py`, each with DOI): Sugiyama et al. 2013 (radar 2009: volume
  0.061 km³, upper bound 0.066; centre-line thickness at 5120–5300 m 60/45/31 m in 1982/1996/2009; bed frozen in the
  ablation area) and Stumm et al. 2021 (stakes 2011–2017: −0.80 ± 0.28 m w.e./yr, yearly values, ELA 5380–5518 m,
  gradient 1.04 ± 0.12 m w.e./100 m; area 1.61 km² in 2012). Model centre-line equivalent = 75th percentile of
  thickness in the band.
- Outline: RGI60-15.03954 (2.107 km², Nov 2000). GLIMS WFS layers `GLIMS:RGI_SouthAsiaEast` and
  `GLIMS:RGI2000-v7.0-G-15_south_asia_east_epsg3857` return EPSG:3857, so reproject before saving.

## Reference numbers (regression check after changes; 50 m grid, default settings)
- Melt factors: ice 8.63, snow 5.3 mm w.e. °C⁻¹ d⁻¹ (Shea et al. 2015, Table 2 initial values; their Everest
  calibration 9.7/5.4 gives gradient 0.76 but only 5 matches). Litt et al. 2019 (doi:10.1038/s41598-019-41657-5)
  Table S4 Yala point values are too erratic to use (ice 0–9.0, snow 0–18.5).
- Sunshine rule (`melt_model="eti"`, teacher toggle, **off by default**): TF 2.0 mm w.e. °C⁻¹ d⁻¹ and SRF 0.1 mm w.e.
  W⁻¹ m² d⁻¹ (Litt et al. 2019 Table S4, Yala monsoon 2014 and 2016; chosen before running). Station inputs from the
  Yala Glacier AWS: SW_in 128 (Sep)–307 (Mar) W m⁻², albedo ice 0.23 / snow 0.70 (daily, split at 0.4, Litt's
  threshold); daily-T spread 0.68–3.28 °C (Base Camp) turns monthly means into a share of melting days (normal
  distribution), so melt has no jump at 0 °C. Litt gives no T_ETI value; the model's 0 °C is used.
  **Snow ageing** (on within "eti"): snow albedo = old + (fresh − old)·rt/(1+rt), r = wet-day share × snow fraction,
  i.e. the mean of an exponential decay under random snowfalls. Fitted at the Yala Glacier AWS 2016–2019
  (`icimod_aws.snow_ageing`: SR50 surface rise ≥ 2 cm = snowfall, 767 snow days): fresh 0.79, old 0.64, 2.8 days
  (R² 0.23; thresholds 1–5 cm / 30–120 days give 0.76–0.81, 0.62–0.66, 2.4–4.5 d). Wet-day share (≥ 1 mm) from the
  Base Camp gauge, trusted months only (1–5 per calendar month, so weak). Form from Oerlemans & Knap (1998).
  Results ("eti" + ageing): 7/2/2 (gradient 0.59, area 2012 off), tongue −56 vs −44 m, RMSE 7.1 m, shift +0.28 °C,
  today's climate keeps 10 %, +1.5/+2/+4 °C gone ~2080/2071/2057. Constant snow albedo 0.70 gave 6/3/2 (gradient
  0.56), −55 m, 7.1 m, +0.31 °C, 10 %. Every threshold variant and a 20-day decay give gradient 0.59–0.61, so snow
  albedo is not the main cause of the gradient misfit.
  Sensitivities (constant snow albedo): SRF 0.2 (Litt's whole-year 2014/2017 fits) → gradient 0.83, 6/5/0, shift
  −0.55; on-ice air (T_ETI +1.9 °C) → 0.42, 4/4/3; both → 0.69, 7/3/1. SRF 0.2 + ageing → 0.92, 7/4/0, but the owner
  decided (31 Oct 2026) that SRF must not be picked after seeing the reality check: that would be tuning to a check.
  Scripted variants must use `ClimateParams.from_record(record, ..., melt_model="eti")`, never `ClimateParams(...)`
  (that silently uses the idealised climate).
- Calibrated station temperature 3.91 °C: the tuning shift on the station-corrected record is **+0.24 °C**
  (+0.05 with one 8 mm factor; +1.41 with a constant 6 °C/km; ERA5-Land climatology +1.42 °C). ELA 5422 m
  (1981–2015) → 5532 m (today).
- Thinning (m/yr), measured vs model: 1981–2007 −0.44 / −0.51; 2007–2015 −0.91 / −0.85; 1981–2015 −0.54 / −0.60.
- 2015 band comparison RMSE ≈ 8.1 m (cell-weighted). Known misfit: the tongue (5100–5200 m) thins too much (−63 vs −44 m).
  The upper glacier is close.
- Area 2.09 km² (1981) → 1.78 (2015) → 1.46 (end 2025). Futures from end-2025: today's climate keeps ~18 % of
  the ice to 2100; +1.5 °C by 2100 → gone ~2084; +2 °C → ~2073; +4 °C → ~2057 (one melt factor: 15 % / 2081 / 2072 /
  2056; constant 6 °C/km: 27 % / 2094 / 2080 / 2060).
- Reality check (standard settings): 7 match, 3 close, 1 off. Matches: thinning 2007–2015, volume 2009 (0.061 vs
  0.061 km³), centre thickness 1982/1996/2009 (60/45/31 vs 59.9/46.6/32.9 m), mean MB 2012–17 (−0.80 vs −0.72), ELA
  (5380–5518 vs 5467). Close: thinning 1981–2007, area 2006/2012 (2.07/1.88 vs 1.82/1.61: outline definition).
  Off: SMB gradient 0.70 vs 1.04 (history: 0.77 raw seasons → 0.87 station seasons, September at 0 °C at the ELA →
  0.62 measured lapse, monsoon 5.1 °C/km → 0.70 snow/ice factors; next suspect: shortwave radiation).
  Stake years: 1 of 6 within error.
- Station checks (model minus measured, °C, year / Jun–Sep / Dec–Feb): Kyanjing +0.18 / +0.26 / −0.14 (72 months);
  Yala Base Camp +0.24 / +0.30 / −0.07 (73 months); Yala Glacier (on ice) +0.93 / +1.23 / +0.58 (40 months). Kyanjing
  and Base Camp both feed the climate (seasons, lapse), so the independent part is the ~0 tuning shift. Measured cooling Kyanjing → Base Camp
  5.7 °C/km (63 months; Jun–Sep ~5.1, Feb–Apr ~6.7–7.0); Base Camp → glacier station −1.9 °C (ice-cooled air).
  Monthly means vs daily means change positive degree-days by only ~0.15 °C equivalent at both Yala stations.
  Kyanjing precipitation in the 33 trusted months: station 1556 mm, model 2096 mm.
If a change moves these, say so explicitly and explain why.

## Testing rules
- Halfar dome + mass-conservation tests guard the flow numerics; `test_ice_domain_*` and
  `test_thickness_ignores_terrain_outside_glacier` guard the domain logic; `test_kyanjin_record_matches_station_facts`
  guards the climate data; `test_equal_melt_factors_give_the_single_factor_model`, `test_snow_melts_slower_than_ice`
  and `test_separate_factors_steepen_the_smb_gradient` guard the snowpack; `test_snow_albedo_follows_snowfall_frequency`,
  `test_snow_ageing_cuts_melt_high_up_and_adds_it_low_down` and `test_radiation_constants_match_station_files` guard the
  sunshine rule's snow ageing; `test_aws_reader_quality_control`, `test_kyanjing_aws_matches_known_facts`,
  `test_seasonal_correction_constants_match_station_file`, `test_lapse_rate_constants_match_station_files`,
  `test_measured_monthly_lapse_rates`, `test_station_faults_moves_and_lapse_rates`,
  `test_langtang_stations_known_facts`, `test_yala_climate_matches_kyanjing_station` and
  `test_yala_model_monsoon_matches_base_camp` guard the AWS readers, the seasonal correction and the station checks. `test_yala_reality_check` guards the field-data matches; `test_app.py` drives the lab UI; `test_web.py` checks every
website endpoint (and input validation), that every `data-guide` hook has guide text, and that the deploy
bundle gives the same answers as the raw data. Check the website itself in a
browser after front-end changes. When the model changes, reread the guide's mission answers: they are built from live
numbers, but their wording ("the shrinking almost stops", "the tongue thins first") describes today's results.
Yala tests are skipped when DEMs are absent.
- Add a test for every new physics component or data source.

## Extending
- **New glacier:** `GlacierSite` in `SITES` (bounds ≥1 km beyond the glacier, DEMs, outline GeoJSON in UTM,
  `vertical_datum`). It needs a climate record for its valley too.
- **New ICIMOD station:** an `AwsStation` in `icimod_aws.STATIONS`. Inspect the columns, timestamp formats and the
  station sheet first; list faults in `bad_periods`, moves in `moves`; check PVOL against the bucket gain.
  `validation.station_comparison` compares any station with the model's weather (uses the month's `z_m`).
  After changing station QC, rerun `scripts/kyanjing_offsets.py` and update `AWS_MINUS_ERA5LAND` and
  `KYANJIN_TO_BASE_CAMP_LAPSE`. The teacher lapse slider scales the 12 measured rates to its yearly mean.
- **New field measurement:** a `Measurement` in the site's `measurements` with its DOI; add a model equivalent to
  `validation.MODEL_VALUES` for a new `kind`. Copy uncertainties exactly as the source states them; never invent one.
- **New preset:** `PRESETS` (a `ClimateChange`) with a one-sentence student-friendly `notes`. Describe local warming
  relative to *today*; never label local warming with global targets (e.g. "Paris").
- **Figures:** `viz.py`. `CATEGORICAL` in fixed slot order per scenario (never cycled; the app caps kept runs at 7);
  `INK` for the modelled past and the "today's climate" baseline; the Streamlit lab's 3D view uses `glacier_animation` (Play + slider); the website's 3D view is three.js
  (`web/static/glacier3d.js`, fed by `glacier_scene`: plain numbers, only the look is stylised). It is true scale (no
  vertical stretch); off the ice it adds Copernicus GLO-30 detail (`core.display_relief`, zero at model grid points,
  kept in the bundle); snow patches are a GPU shader around the model's snowline (mean-free offsets, labelled "for
  looks"); ground = `scripts/fetch_ground_colours.py` (median of autumn Sentinel-2 scenes). Check that no overlay chips overlap at
  1280/768/600/390/360/320 px after changing its overlay;
  `ICE_RAMP` thickness; `DH_DIVERGING` (red = thinning); neutral greys for terrain; never dual y-axes.

## Licence
Code: AGPL-3.0-or-later (`LICENSE`). Data keep their own licences (see README "Data credits"). Only add
dependencies and data whose terms are compatible, and credit every new data source in the README.

## Working style
- Keep `app/` and `web/` free of physics and `himsim` free of Streamlit and FastAPI. Student-facing text in
  `web/api.py` and `app/streamlit_app.py` must say the same thing; change both together.
- Don't commit or push unless asked. `main` is the published branch (github.com/Binamraaa/HimSim).
