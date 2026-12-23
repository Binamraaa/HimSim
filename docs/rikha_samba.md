# Rikha Samba Glacier in HimSim

Rikha Samba Glacier lies in Hidden Valley, Mustang (~28.82 N, 83.49 E), north of Dhaulagiri in the rain shadow of
the main Himalaya. It is an ICIMOD benchmark glacier, like Yala. HimSim models it from open data: the RGI 6.0
outline, the SRTM 2000 surface, Copernicus GLO-30 terrain, ERA5/ERA5-Land weather, and the published field studies
listed below.

## How close the model comes to the field studies

These are the results the website shows (*Can we trust it?*, Rikha Samba), read on 23 Dec 2026 after an audit: the
Hidden Valley ERA5/ERA5-Land record, on the website's 150 m grid. **Matches** means inside the measurement's stated
uncertainty (or within 10 % if none is given), **close** means within 25 %. A snowline is a height above sea level, so
"within 25 %" would say nothing there: for snowlines, close means within 100 m. Rerun them with
`python scripts/rikha_samba_check.py`, which uses a finer 50 m grid, so its numbers can differ a little.

| Check | Measured | Model | Result |
|---|---|---|---|
| Deepest ice, 2015 | 178 ± 2 m, radar (Gilbert et al. 2020) | 165 m | Close |
| Average mass balance, 2011–2017 | −0.39 ± 0.32 m w.e. per year, stakes (Stumm et al. 2021) | −0.35 m w.e. per year | Matches |
| Average snowline (ELA), 2011–2017 | 5724–5872 m (Stumm et al. 2021) | 5887 m | Close (15 m above the range) |
| Average snowline (ELA), 2011–2021 | 5829 ± 54 m (Gurung et al. 2023) | 5901 m | Close (18 m above the range) |
| Growth of melt going down, near the snowline | 0.36 m w.e. per 100 m (Stumm et al. 2021) | 0.35 m w.e. per 100 m | Matches |
| Growth of melt going down, on the tongue | 1.48 ± 0.25 m w.e. per 100 m (Stumm et al. 2021) | 0.49 m w.e. per 100 m | **Off** (a third of it) |
| Glacier area, 2010 | 5.70 km², satellite image (Stumm et al. 2021) | 6.25 km² | Matches (10 % too large) |
| Glacier area, 2020 | 5.62 km², Landsat (Gurung et al. 2023) | 5.92 km² | Matches (5 % too large) |

So 4 of the 8 checks match, 3 are close and 1 is off. They are not eight independent tests: the two snowline periods
overlap, and the stake average and the snowlines come from the same years as the tuning. Ice depth, area and the growth
of melt down the tongue are the harder tests.

**Single years are much weaker.** Of the 8 years with stake measurements (2012–2019), only 1 falls inside the
measurement's error bar, and simply using the average every year would come closer. One big reason is a shortcut: for
each past year the model shifts all 12 months by the same amount, so a mild winter counts like a hot summer. Giving every
year its own monthly weather cuts the typical error from about 0.6 to 0.4 m w.e.; that change is planned, not made. The
weather is also a reconstruction, not a station on the glacier. Future runs are "what if" experiments, not forecasts.

**The headline loss has a range.** The website's 23 % lost from 2000 to 2025 becomes 17 to 30 % when the uncertain inputs
are changed one at a time (`python scripts/uncertainty_ranges.py rikha-samba`). That is a range of what was tried, not a
confidence interval.

**Rain and snow.** 20 % more or less changes the model's yearly balance by about 0.1 m w.e. Gurung et al. (2023) found
0.35 to 0.44. The model reacts in the right direction, three to four times too weakly.

**Before the tuning years.** With the weather of 1974–1994 the model loses about 0.3 m w.e. a year. Surveys found 0.57
(reported by Gilbert et al. 2020), so it gets about half of the loss in that period.

**The last years are the least certain.** Since about 2020 ERA5-Land is roughly half a degree warmer than ERA5 here,
compared with before, and no published stake data after 2021 were found. The fast loss the model shows after 2022 rests on that.

**The estimated bed (fixed 23 Dec 2026).** Until then the ice at the very edge of the glacier started far too thick on the
150 m grid: 142 m at the tip of the tongue, with about 55 m just above it. The thin part melted through around 2022–2026
while the thick tip survived, so a hole opened in the 3D view. It came from the estimate, not from the climate. The surface slope is
now fitted to the cells around each point, and the taper starts at the glacier's edge (`edge_aware_thickness` in
`himsim/glacier/sites.py`). The hole is gone, the tongue retreats from its tip, and the deepest ice sits in the middle of
the glacier, where the radar found it. Yala keeps the old rule: on its 50 m grid the new one agrees less well with Yala's
radar.

**Response to warming.** On the 2000 glacier surface, 1 °C of warming changes the model's yearly mass balance by
−0.72 m w.e. and 1 °C of cooling by +0.54. Gurung et al. (2023) give −0.54 to −0.70 m w.e. per °C, so the model is at
the sensitive end. (An earlier test with stand-in weather, 21 Dec 2026, gave about −1.0.)

What these checks do not test: the overall ice loss. The model is tuned to match the satellite mass balance of
Hugonnet et al. (2021), −0.44 ± 0.14 m w.e. per year for 2000–2020, so that number agrees by design. The stake
average for 2011–2017 (−0.39 ± 0.32, Stumm et al. 2021) falls inside that tuning period, so it is only partly
independent. To reach the satellite value, the reanalysis temperature had to be raised by 2.13 °C (Yala needed 0.24 °C),
a sign of how much a station record would help here.

## Compared with Yala

| | Yala | Rikha Samba |
|---|---|---|
| Tuned to | Its own survey maps, 1981 → 2015 | A satellite average, 2000–2020 |
| Starting surface | Survey map, 1981 | SRTM radar, February 2000 |
| Temperature | Corrected to the Kyanjing station, month by month | Reanalysis only (station data not public) |
| Cooling with height | Measured between two Langtang stations | Borrowed from Langtang |
| Precipitation | Long-term gauge average, 867 mm | One measured year, 450 mm (1998/99) |
| Field checks | 7 of 11 match, 3 close, 1 off (how fast melting increases going down the glacier) | 4 of 8 match, 3 close, 1 off (the same one, on the tongue) |

Yala is the better-constrained glacier and stays HimSim's main example. Rikha Samba is still worth having: it is a
dry, rain-shadow glacier whose average loss, snowline and warming response come out about right, which lets
students compare two very different Himalayan climates. Its numbers should be read as "right on average, with known
gaps": the weakest parts are precipitation, single years and the melt on the tongue.

The scripts named on this page come with HimSim's Rikha Samba code. If your copy of the repository does not have them
yet, the website runs the same model and shows the same checks.

## What would make it better

- Hourly data from the Rikha Samba weather station (ICIMOD, doi:10.26066/RDS.26858, by request) to correct temperature
  and cooling with height. Its rain gauge is reported unreliable, so it would not fix precipitation.
- ICIMOD's stake data by elevation (ICIMOD Regional Database, sign-in) to check melt going down the glacier.
- The raw 2015 radar files (ICIMOD, doi:10.26066/RDS.36030) to replace the estimated bed with a measured one.

### Data that exists for these gaps (searched 21 Dec 2026)

- **Independent thinning maps (fixes the warming check):** NASA/NSIDC *High Mountain Asia Gridded Glacier Thickness
  Change from Multi-Sensor DEMs* v1 (doi:10.5067/GGGSQ06ZR0R8; KH-9 Hexagon and ASTER, 30 m, 1975–2000 for ~650 and
  2000–2016 for ~1,040 Himalayan glaciers; Maurer et al. 2019). Free with a NASA Earthdata account. Thinning by
  height band over 1975–2000 would test the model's warming response without touching the 2000–2020 tuning.
- **Longer precipitation pattern:** the High Asia Refined analysis (HAR, TU Berlin; v1 2001–2014, 10 km, free
  download) and NASA/NSIDC *High Mountain Asia 1 km 6-hourly Downscaled Meteorological Data 2003 to 2018* (Earthdata
  account). Both give many years at the glacier instead of one, though their level still needs a gauge.
- **Long gauge records:** DHM stations in Mustang (Jomsom, Marpha and others in the Kali Gandaki valley) through
  DHM's data request form and fee (dhm.gov.np, Request data). They sit 2,500–3,000 m lower and about 25 km east,
  so they would set the year-to-year pattern, not the glacier's level.

### NASA thinning maps: download steps

HimSim reads them when they are on disk (`validation.thinning_map_checks`, printed by `scripts/rikha_samba_check.py`):
1975–2000 is checked by feeding that period's weather to the tuned model (a test of its warming response that the
2000–2020 tuning never saw), and 2000–2016 against the history run, glacier-wide and by height band.

Rikha Samba is glacier **RGI60-15.04847**, so its files carry **15.04847** in the name, with the period, e.g.
`HMA_Glacier_dH_2000_2016_..._15.04847....nc` and the same with `1975_2000`. (File naming as seen in the NSIDC
tool, 21 Dec 2026; the script below does not depend on it.)

1. Make a free NASA Earthdata account (the *Log in* link on any NSIDC data page).
2. Either download the two files from the NSIDC data access tool
   (https://nsidc.org/data/data-access-tool/HMA_Glacier_dH/versions/1/; filter to 28.78–28.88 N, 83.45–83.55 E, and
   pick the names with 15.04847) into one folder, or let the script fetch them: `pip install earthaccess`.
3. Extract them into the files HimSim reads:
   `python scripts/fetch_rikha_samba_thinning.py --folder "<the folder>"`, or `... --download`. It keeps files that
   cover Rikha Samba (preferring 15.04847), picks the thickness-change variable rather than the uncertainty, and
   writes `rikha_samba/hma_dh_1975_2000.tif` and `hma_dh_2000_2016.tif` in the data folder (git-ignored). The
   1975–2000 set covers ~650 of the ~1,040 glaciers, so Rikha Samba may only have 2000–2016.
4. Check the printed median is a small negative number per year (the NSIDC user guide gives the units); HimSim
   refuses a glacier median over 10, which would mean a total change.
5. Run `python scripts/rikha_samba_check.py`.

## References

- Fujita, K., Nakawo, M., Fujii, Y. and Paudyal, P. (1997). Changes in glaciers in Hidden Valley, Mukut Himal,
  Nepal Himalayas, from 1974 to 1994. *Journal of Glaciology* 43(145), 583–588. doi:10.3189/S002214300003519X
- Fujita, K., Nakazawa, F. and Rana, B. (2001). Glaciological observations on Rikha Samba Glacier in Hidden Valley,
  Nepal Himalayas, 1998 and 1999. *Bulletin of Glaciological Research* 18, 31–35. (The ≈450 mm precipitation,
  October 1998 – September 1999; HimSim cites it as reported by Gurung et al. 2023.)
- Gilbert, A., Sinisalo, A., Gurung, T. R., Fujita, K., Maharjan, S. B., Sherpa, T. C. and Fukuda, T. (2020). The
  influence of water percolation through crevasses on the thermal regime of a Himalayan mountain glacier.
  *The Cryosphere* 14(4), 1273–1288. doi:10.5194/tc-14-1273-2020 (radar ice thickness, 178 ± 2 m; 370 mm per
  year precipitation)
- Gurung, T. R., Kayastha, R. B., Fujita, K., Joshi, S. P., Sinisalo, A. and Kirkham, J. D. (2023). A long-term
  mass-balance reconstruction (1974–2021) and a decadal in situ mass-balance record (2011–2021) of Rikha Samba
  Glacier, central Himalaya. *Journal of Glaciology* 69(276), 723–736. doi:10.1017/jog.2022.93 (stake balance
  2017–2019, snowline 2011–2021, 2020 area, weather station height, warming sensitivity, ERA5-Land ratio)
- Hugonnet, R., McNabb, R., Berthier, E., Menounos, B., Nuth, C., Girod, L., Farinotti, D., Huss, M., Dussaillant,
  I., Brun, F. and Kääb, A. (2021). Accelerated global glacier mass loss in the early twenty-first century.
  *Nature* 592(7856), 726–731. doi:10.1038/s41586-021-03436-z (tuning target)
- Stumm, D., Joshi, S. P., Gurung, T. R. and Silwal, G. (2021). Mass balances of Yala and Rikha Samba glaciers,
  Nepal, from 2000 to 2017. *Earth System Science Data* 13(8), 3791–3818. doi:10.5194/essd-13-3791-2021 (stake
  balance 2011–2017, snowline range)
- ICIMOD. Meteorological data from Rikha Samba automatic weather station. Regional Database System,
  doi:10.26066/RDS.26858, CC BY 4.0 (station location; the public download holds the station sheet only, no data)
- ICIMOD. Raw GPR data of Rikha Samba Glacier, 2015. Regional Database System, doi:10.26066/RDS.36030, CC BY 4.0
  (not yet used)
- Maurer, J. M., Schaefer, J. M., Rupper, S. and Corley, A. (2019). Acceleration of ice loss across the Himalayas
  over the past 40 years. *Science Advances* 5(6), eaav7266. doi:10.1126/sciadv.aav7266. Data: NASA NSIDC
  *High Mountain Asia Gridded Glacier Thickness Change from Multi-Sensor DEMs* v1, doi:10.5067/GGGSQ06ZR0R8
  (thinning maps, 1975–2000 and 2000–2016)
- RGI Consortium (2017). Randolph Glacier Inventory 6.0, RGI60-15.04847. doi:10.7265/N5-RGI-60
- Weather: ERA5 (Hersbach et al. 2020) and ERA5-Land (Muñoz-Sabater et al. 2021), Copernicus Climate Change
  Service, via Open-Meteo (CC BY 4.0). Cooling with height from the Kyanjing and Yala Base Camp stations
  (doi:10.26066/RDS.22464, doi:10.26066/RDS.26859), as Gurung et al. (2023) also did for Rikha Samba.
