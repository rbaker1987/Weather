# Weather app roadmap (2026-12-11)

Constraint that shapes everything: Render **free** web service, no permanent DB, no paid services.
Sleeping instance (cold starts), ephemeral disk, one worker. Every upgrade must be stateless-first.
Audience: the owner. The app stays **non-commercial** for now (decided 2026-12-02), so Open-Meteo's
free tier is acceptable; avoid choices that would block going public later.

## Done

Merged in PR #102 (stateless redesign + model comparison):

- Celery/Redis removed; climate analysis computed on demand by `lat`/`lon` (`climate_data.py`,
  `/api/climate-indices/`); the `Location` table and every persisted forecast model, API, signal,
  importer and command dropped (migration 0023); `render.yaml` made accurate; dependencies pruned.
- `upstream.get_json` shared cache; parallel place and model fetches; per-model "unavailable"
  reasons; `/healthz/`.
- Model Agreement (`model_spread.py`, `/api/model-spread/`) and Recent Accuracy
  (`forecast_verification.py`, `/api/forecast-verification/`, temperature only, nearest NWS station).

Merged 2026-11-19 (the 2026-11-18 plan, tracks B to E):

| Item                     | PR   | Notes                                                         |
| ------------------------ | ---- | ------------------------------------------------------------- |
| B1 panel JSON endpoints  | #103 | `/api/place/<panel>/`                                         |
| B2 place page shell      | #104 | server-rendered fragments per panel, own retry                |
| B3 shareable URLs        | #106 | models, days, climate date in URL; last place in localStorage |
| B4 NOMADS telemetry      | -    | dropped: NOMADS was already disabled, so it was removed       |
| C1 real normals          | #111 | 1991-2020 from Open-Meteo Archive                             |
| C2 sample-size warnings  | #107 | warnings, multiple-testing summary, caveats                   |
| C3 analog years          | #108 | scaled-distance ranking vs latest index values                |
| C4 CSV export            | #109 | client-side                                                   |
| D1+D2 radar              | #105 | radar already existed; now US-coverage gated                  |
| E1+E2 seasonal outlook   | #110 | ENSO only (PDO file stale since Aug 2025)                     |
| NOMADS removal           | #112 | dead code, xarray and cfgrib dropped                          |
| Invalid coordinates page | #113 | 400 page instead of broken JS                                 |
| Roadmap                  | #114 | this file                                                     |
| Regional reports         | #115 | East Texas and NM Mountains served inside the app             |

CI follow-ups: whole-repo lint green on master (#117, #118), whole-repo lint on every PR (#120),
pre-PR lint script fix (#121), quieter Dependabot PRs (#122, #123).

Merged 2026-11-30 to 2026-12-01 (Track M, the model-run meteogram): M0 #125, M1 #126, M2 #128,
M3 #129, M4 #130, M5 #132, plus follow-ups #127, #131 and #133 (see Track M below).

Built 2026-12-02 in one PR, #135 (the rest of the plan): F5 `pip-audit`, F2-F3 `views/` package, F1 mypy
gate (it found the hourly feels-like bug, fixed in the same PR), F4 test files grouped by module,
D3 alert shapes on the radar map, C5 index-phase composites, F6 truststore in `manage.py`. With that,
every planned item is done; what remains is the "Before going public" list.

Follow-ups merged 2026-12-03: `collectstatic` output no longer tracked (#136), `make test` runs the
CI pytest command (#137), dead code removed from `weather.js` (#138), and three local-day fixes:
regional report age (#139), hourly sunrise and sunset (#140) and model verification (#141).

## Known findings

- Python `requests` cannot verify TLS on the owner's Windows machine (curl can). Fixed by F6:
  `truststore` is a dev dependency and `manage.py` calls `truststore.inject_into_ssl()` when it is
  installed (`WEATHER_TRUSTSTORE=0` skips it); production never runs it.
- `npm run lint:js` showed about 550 CRLF-only errors on a Windows checkout; `.gitattributes` now
  checks text files out with LF, so a fresh clone is clean (an existing clone needs its files checked
  out again).
- Open-Meteo's free tier is non-commercial and rate-limited: the main risk of going public.
- NOAA retired NAM on 2026-11-03 and replaced it with RRFS. The app now offers RRFS
  (`ncep_rrfs_conus`, 3 km) and RRFS-NA (`ncep_rrfs_north_america`, 13 km, also covers Alaska,
  Canada and Mexico); both run to 84 h from the 00/06/12/18Z runs, and `/models/NAM/` redirects to
  RRFS. HRRR stays: NOAA retires it only with RRFS v2 (MPAS core, no date yet), and Open-Meteo
  keeps serving it until then.
- Open-Meteo moved the GEM metadata: `cmc_gem_gdps` and `cmc_gem_rdps` stopped in May 2026; the
  live domains are `cmc_gem_gdps_15km` and `cmc_gem_rdps_10km`.
- Pressure levels the old `ModelDetailView` got from the forecast API (checked 2026-11-30): GFS
  and HRRR 21 (975-500 hPa every 25, plus 400); RRFS and RRFS-NA 17; GEM and RGEM 13; ICON 10;
  ECMWF 6 (925 hPa and up); NBM none. Its precipitation-type classifier guessed snow, sleet and
  freezing rain from those levels; M5 removed it with the view.

## Decisions

- Radar is **US only** (NWS/MRMS), zoomed to the region around the place, hidden outside the US.
- Normals are **real 1991-2020 averages** computed from the Open-Meteo Archive, labeled
  "1991-2020 average at this location" (not NOAA station normals).
- Seasonal outlook stays, clearly labeled analog-based and low skill.
- NOMADS raw GRIB parsing: removed (it was already disabled in `ModelDetailView`).
- Optional PRs C5 and D3 are included.
- Meteogram (Track M): a new page and module, not an extension of `/models/<name>/`, which is
  retired once the meteogram covers it. Plotly.js on that page only. Every model the app offers,
  with RRFS and RRFS-NA in place of NAM. US units (°F, mph, in, hPa), times
  in the place's local time with the run also shown in UTC. The full run is fetched and the chart opens on the first 3 days. Surface panels
  first, cross-section next, run-trend overlay optional.
- Rules for every PR: Conventional Commits, coverage >= 90% and diff coverage >= 80%, ruff, no
  persisted state, never label monthly indices as daily, no push/PR/auto-merge without approval.
- Model comparison (Track N, decided 2026-12-02): a "Compare models" **mode on the meteogram page**,
  built on `meteogram.MODELS`. It **replaces** the models page chart and the place page's model
  comparison; `/api/model-comparison/` and its `MODEL_CONFIGS` are then deleted, leaving one model table.
- Ensembles (Track P, decided 2026-12-02): **GEFS 0.25° and ECMWF IFS 0.25° ENS** only.
- Later or dropped: a Skew-T sounding waits until after Track P (archived runs keep only 10 levels);
  precipitation in Recent Accuracy is dropped (too noisy against point gauges).

## Plan (PRs by track)

Tracks C, D and F below are built (see Done). Next: Track U (usability), then Track N, then Track P.

### Track M: model-run meteogram

| PR  | Content                                                                                                                                      | Depends on | Size |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ---- |
| M0  | Fix the run time in `ModelDetailView` (use the model's `meta.json`); report whether its precipitation-type classifier runs on missing levels | -          | S    |
| M1  | `meteogram.py` service, `/api/meteogram/` and `/api/meteogram/runs/` (built, see below)                                                      | -          | M    |
| M2  | Meteogram page with place, model and run pickers and the surface panels; links from the place page and the navigation (built)                | M1         | M    |
| M3  | Time-height cross-section: humidity shading, temperature contours with a bold 32°F line, wind arrows by level (built)                        | M2         | M    |
| M4  | Run-trend overlay: the last few runs on temperature and precipitation (optional, built)                                                      | M2         | S-M  |
| M5  | Redirect `/models/<name>/` to the meteogram and remove `ModelDetailView`; decide what to keep of its precipitation-type logic (built)        | M3         | M    |

**Data source.** Past runs come from Open-Meteo's Single Runs API
(`single-runs-api.open-meteo.com/v1/forecast`, `run=YYYY-MM-DDTHH:MM` in UTC), whose series starts
at the run start. The newest run comes from the forecast API, because the archive often lags it by
a cycle; hours before the run start are dropped there. Free for non-commercial use, same rate
limits. Checked from the owner's machine on 2026-11-30:

- Model ids (the same on both APIs): GFS `gfs_global` (not `gfs_seamless`, which blends in HRRR),
  ICON `icon_global`, ECMWF `ecmwf_ifs025` (the 9 km `ecmwf_ifs` has no pressure levels), AIFS
  `ecmwf_aifs025_single`, GEM `gem_global`, RGEM `cmc_gem_rdps`, HRRR `ncep_hrrr_conus`, RRFS
  `ncep_rrfs_conus`, RRFS-NA `ncep_rrfs_north_america`, NBM `ncep_nbm_conus`.
- Archived runs: every 6 hours for most models, 00Z and 12Z for GEM, every 3 hours for HRRR and NBM
  (they run hourly; only the latest hourly run is offered). Archives start 2026-04-02 (RGEM
  2026-04-04, GEM 2026-08-19, RRFS 2026-09-27) and have occasional gaps.
- Run length varies by cycle (ICON 180 h at 00/12Z, 120 h at 06/18Z; HRRR 48 h at 00/06/12/18Z,
  18 h otherwise), so trailing empty hours are trimmed. The latest GFS, ECMWF and AIFS runs end up
  to about a day short, because the forecast API's 16-day window starts at local midnight.
- Levels: the archive keeps 10 (1000, 925, 850, 700, 600, 500, 400, 300, 250, 200 hPa) and the
  forecast API up to 14 for the latest run; NBM has none, and some archived runs (GEM 2026-11-29
  12Z) have none either.
- Fields differ by model: ICON has no lifted index; ECMWF also no freezing level; AIFS also no gusts
  or CAPE; GEM and RGEM no CAPE in the archive; NBM no cloud layers or sea-level pressure. Panels
  without data are hidden, never drawn as zeros.
- A full run is 7-160 KB of JSON and takes 0.5-2 s (RRFS-NA up to 6 s).

**M1 (built).** `weather/meteogram.py` holds the model table and run validation (a real archived run
hour, not in the future, inside the archive; the latest run by its time is always allowed) and
fetches the full run in °F, mph and inches (freezing level in feet). `/api/meteogram/?latitude=
&longitude=&model=&run=` returns UTC valid times, hours since the run start, the place's time zone,
the surface series, the levels and per-level profiles that have data, units, and the missing
fields. Results are cached per model, run and place: 24 h for past runs, 10 min for the latest (the
run time from `meta.json` for 60 s). 400 for bad input, 404 with a reason for an unavailable run or a
place outside the model, 502 on upstream failure, 60 requests per hour per IP.
`/api/meteogram/runs/?model=` lists the last 7 days of runs, newest first (240 per hour per IP).

**M2 (built).** `/weather/<lat>,<lon>/meteogram/?name=&model=&run=` (`MeteogramView`,
`meteogram.html`, `static/weather/js/meteogram.js`). Nothing is fetched until the user presses Run,
except that a URL that names a model (a shared view) loads at once; the URL then carries the model and
the exact run. Run picker: the recent-runs dropdown plus a free-text run field. Plotly 3.0.1
`plotly-cartesian` from cdnjs (it also has the heatmap and contour traces M3 needs). Panels on one time
axis in the place's local time, opening on the first 72 hours (3 days, 7 days and whole-run buttons):
temperature, dewpoint and feels-like with a 32°F line; precipitation bars split into rain and
snow/ice (liquid) plus running totals of precipitation and snowfall; low, mid and high cloud (total
cloud when the layers are missing); wind and gusts with direction arrows; sea-level pressure; CAPE and
lifted index. Each panel has its own legend, titled with the panel name. Panels without data are
hidden and the missing fields are listed. The run is labeled in UTC and local time ("12Z Mon, Nov 30
(Mon, 6 AM CST)"). A place outside a regional model gets the API's message plus which models cover it.
Linked from the place page header and a Meteogram nav item (the last place viewed in this browser).

**M3 (built).** An "Upper air" panel at the top of the meteogram, on the same time axis: relative
humidity shaded green from 70% up (smoothed), red temperature contours every 10°F with labels, a bold
blue 32°F contour, and wind arrows at the standard levels (925 to 200 hPa) every 3 hours (6 for runs
over 4 days), colored by speed, with level, direction and speed on hover. The pressure axis is log
scale with the ground at the bottom and ticks at the standard levels. Uses the levels each run has
(10 archived, up to 14 for the newest run); hidden for NBM and other runs without levels, which list
"upper-air levels" as missing. Front end only: the M1 API already returns the profiles.

**M4 (built).** An "Earlier runs" control (Off, Last 2, Last 4) on the meteogram overlays the previous
runs of the same model: fainter red temperature lines (older runs fainter) and precipitation totals
counted from the current run's start, so each covers the same hours. One legend entry stands for all
of them; hover names each run. Runs that are not archived yet, incomplete in the archive (GFS
2026-11-29 12Z has no temperature or precipitation) or rate limited are skipped with a note. Off by
default; the choice is kept in the URL (`&trend=2|4`). Front end only: each run is one cached
`/api/meteogram/` call.

**M5 (built).** `/models/<name>/` permanently redirects to the meteogram: with `latitude` and
`longitude` it opens that place's meteogram for the model (NAM maps to RRFS), otherwise the
`/meteogram/` start page. `ModelDetailView` (about 1,250 lines), its template, the unused
`temp_location.html`, `model_runs.parse_run_time` and their tests are removed; the models page cards
open the meteogram. The detail page's precipitation-type classifier was not carried over: it guessed
snow, sleet and freezing rain from temperature thresholds, while the meteogram shows the model's own
rain and snow/ice split with the 32°F line and the upper-air panel.

**Risks.** A full run with pressure levels likely counts as 10-20 calls against the free tier's
10,000 a day (past runs are cached). The Single Runs API is slower than the forecast API, so the page
needs a loading state. Plotly's cartesian build is 1.3 MB (about 450 KB compressed), on this page only.

### Track C: climate analysis

| PR  | Content                                           | Depends on | Size |
| --- | ------------------------------------------------- | ---------- | ---- |
| C5  | Composite plots per index phase (optional, built) | C3         | M    |

Review with the `climate-reviewer` agent. C1 to C4 are merged (see Done).

**C5 (built).** `climate_analysis.phase_composites` splits the completed years by each index's
window value: negative at or below -0.5, positive at or above +0.5, neutral between. Daily indices
are first standardized across the years shown (CDAS NAO/AO/PNA and the per-month EPO/WPO z-scores
have different spreads, and a 7-day mean narrows them), so their split is +/-0.5 SD; ENSO's ONI keeps
its own units, +/-0.5 deg C, labeled as warm or cool ENSO states rather than official El Nino / La
Nina episodes. Daily windows averaged over fewer than 6 days are skipped. For mean temperature and
precipitation each phase gets its mean, its anomaly from the mean of the same years, per-field
counts, a per-field `few_years` warning under 10 years, and a seeded permutation-test p-value
against the other years. `/api/climate-analysis/` returns `composites` and `composite_testing`
(tests run, significant, expected by chance), with a matching caveat. The place page draws two
grouped bar charts (faded for few years; n and p in the tooltip) and a collapsible table that marks
p < 0.05 with \* and few years with a dagger. ENSO is labeled "(monthly)".

### Track D: radar and map (US only)

| PR  | Content                                         | Depends on | Size |
| --- | ----------------------------------------------- | ---------- | ---- |
| D3  | NWS alert polygons on the map (optional, built) | D1, B1     | S    |

D1 and D2 are merged (see Done).

**D3 (built).** `/api/place/alert-shapes/?latitude=&longitude=` returns the active alerts at the
place as GeoJSON, from the same cached `alerts/active?point=` response as the alerts panel. Alerts
with a polygon use it; zone-based alerts are drawn with their affected zones' outlines (only
`api.weather.gov/zones/` URLs, cached a day, fetched in parallel, at most 12 per request, the rest
counted in `skipped_zones`). The radar map adds a "Weather alerts" layer, outlined by severity, with
a popup per alert.

### Track F: code health (filler)

| PR    | Content                                                                            | Size |
| ----- | ---------------------------------------------------------------------------------- | ---- |
| F1    | Get mypy green on the 3.14 target and keep it a gate (built)                       | S-M  |
| F2-F3 | Split `views.py` into a `views/` package by page; no behavior change (built)       | S-M  |
| F4    | Consolidate branch-coverage-named test files; delete tests of removed code (built) | S    |
| F5    | `pip-audit` in CI (built); Dependabot stays monthly                                | S    |
| F6    | Fix local Python TLS (built: truststore in `manage.py`)                            | S    |

- **F1:** every function in `weather_app/weather` is annotated under the strict settings in
  `pyproject.toml`; the lint job installs the project with its stubs and fails on any mypy error.
  It found that the hourly API passed wrong keyword names to `calculate_apparent_temperature`, so
  feels-like was always empty when NWS left it out (fixed, with a test that no longer mocks it).
- **F2-F3:** `views/pages.py` (home, regional reports), `views/place.py` (place page and panels),
  `views/models.py` (models page, meteogram, the old `/models/<name>/` redirect). There is no
  climate page view, so there is no `views/climate.py`.
- **F4:** coverage-gap files were merged into the module they test (hourly forecast, model
  comparison, template tags, upstream, place) or renamed after it; no test of removed code was left.
- **F5:** `.github/workflows/pip-audit.yml` audits a fresh install of the production dependencies
  on every PR and weekly. Weekly Dependabot was not added: #122 made it monthly with pip version
  PRs off on purpose, because without a lock file they only raised minimums on paper.

### Track N: model comparison on the meteogram

`/models/` overlays every model on one Chart.js chart from `/api/model-comparison/`, and
`location_detail.html` uses that API too. Its `MODEL_CONFIGS` differs from `meteogram.MODELS`: GFS
comes from `/v1/gfs` and ICON from `/v1/dwd-icon` (seamless blends; GFS mixes in HRRR at short
range), and each model is cut at a fixed `max_days`. So the models page and the meteogram can show
different "GFS" values for the same place and hour. Track N rebuilds comparison on the meteogram's
model table.

| PR  | Content                                                                                          | Depends on | Size |
| --- | ------------------------------------------------------------------------------------------------ | ---------- | ---- |
| N1  | `meteogram.compare()` and `/api/meteogram/compare/`: latest run of several models, surface only  | -          | M    |
| N2  | "Compare models" mode on the meteogram page (`?compare=GFS,ECMWF,...`)                           | N1         | M    |
| N3  | Daily table per model (high, low, precipitation) coloured by the `model_spread` agreement levels | N1, N2     | S    |
| N4  | Models page and place page move onto N1; delete `ModelComparisonAPIView` and `MODEL_CONFIGS`     | N2         | M    |

- **N1:** `?latitude=&longitude=&models=GFS,ECMWF,...`. Surface fields only (temperature, dewpoint,
  precipitation, snowfall, wind, gusts, cloud cover, sea-level pressure). One forecast-API request
  per model, in parallel, with each model's run time from `meta.json`. A model that is unavailable or
  outside its domain gets its own reason and never fails the rest. Cached 10 minutes per model and
  place. About 1 call per model for 7 days, up to about 1.5 for 16 days.
- **N2:** the meteogram's time axis and 3-day / 7-day / whole-run buttons; panels for temperature,
  dewpoint, running precipitation and snowfall totals, wind and gusts, pressure and cloud cover. One
  fixed colour per model on every panel; a legend click hides that model everywhere. Regional
  models (HRRR 48 h, RRFS 84 h) simply stop. Default selection: GFS, ECMWF, ICON, GEM, plus HRRR and
  RRFS inside CONUS. The model list stays in the URL.
- **N3:** reuses the N1 data; no second fetch.
- **N4:** Model Agreement and Recent Accuracy stay on the models page.

### Track P: ensemble plumes

Open-Meteo `/v1/ensemble` (free for non-commercial use): GFS Ensemble 0.25° (31 members, 10 days,
every 6 h) and ECMWF IFS 0.25° ENS (51 members, 15 days, every 6 h).

| PR  | Content                                                                                     | Depends on | Size |
| --- | ------------------------------------------------------------------------------------------- | ---------- | ---- |
| P0  | Spike: measure a member request's real call cost and payload size; record it here           | -          | S    |
| P1  | `ensemble.py` and `/api/ensemble/`: members reduced to percentiles (10/25/50/75/90), cached | P0         | M    |
| P2  | Plume panels in compare mode: member lines, median, 10-90% band, chance of precipitation    | P1, N2     | M    |

- **P1:** temperature, precipitation and wind for every member; the server returns the percentiles
  plus the members for the faint lines. Cached 30-60 minutes (the ensembles update every 6 hours).
- **P2:** precipitation as the chance of more than 0.01, 0.25 and 1 inch by day.

### Track U: usability for novices and hobbyists

From a UI/UX review on 2026-12-11: every page was checked at desktop and phone width against canned
upstream data (the sandbox could not reach the live site). The app has hobbyist depth (meteogram,
model agreement, recent accuracy, composites) but the place page does not explain itself to a
novice; the regional reports already show the pattern to copy (headline, chips, high/low, a compact
week table). Model comparison charts are left to Track N, which replaces them.

| PR  | Content                                                                                                   | Depends on | Size |
| --- | --------------------------------------------------------------------------------------------------------- | ---------- | ---- |
| U1  | Quick fixes: logo, alert details and instructions, non-US place page, empty footer label, nav contrast    | -          | S    |
| U2  | Place page top: a plain-language headline and current conditions on the first phone screen; one control   | U1         | M    |
| U3  | Compact hourly (chart or scrolling strip) and daily rows with the NWS text                                | U2         | M    |
| U4  | Explain the jargon: index help, model descriptions, alert levels, a one-line climate-analysis verdict     | -          | S-M  |
| U5  | Hobbyist detail: dewpoint, gusts, pressure and visibility now; wind direction and gusts by hour           | U3         | S    |
| U6  | Accessibility and consistency: heading levels, card contrast, one time zone (the place's), labelled icons | -          | S-M  |

- **U1:** the logo is SVG text in Impact, so outside Windows it renders as "RALPH⚡WEATHE"; draw
  it without a font. Alerts show only the headline: add the NWS description and instruction ("what
  to do") and a line on advisory / watch / warning. Outside the NWS area the page shows three "not
  covered" boxes and a red hourly error (the hourly API answers 500, not 404): show one notice and
  lead with the model data. Drop the empty "Data refreshed:" footer label. Nav links are about 2.5:1
  on the blue bar; raise them to 4.5:1.
- **U2:** the headline comes from the first NWS period's detailed forecast. On a phone the first
  screen today is navigation (location dropdown, map, meteogram and back buttons); the temperature
  is two screens down. The location dropdown says "Map Location (lat, lon)" under the place's name.
- **U3:** 24 hourly cards take about 2,500 px on a phone, and 14 day/night cards hide a cold front.
- **U4:** NAO/AO/PNA/EPO/WPO/ENSO are bare numbers; model cards do not say what each model is
  (resolution, range, update interval); the climate analysis lists 48 correlations with no verdict
  (for example "1 of 48 passed; about 2.4 would by chance: nothing stands out").
- **U5:** the observation already carries dewpoint, gusts, pressure and visibility.
- **U6:** the place page has two h1s and h5 section titles; the models page has no h1. White text on
  the night cards is about 3.5-4:1. Observation, alert and "updated" times use the viewer's time zone
  without a label, the forecast uses the place's. The per-section download icons have no label.
  Also: the "Location Information" card (NWS office, grid) and the footer's Admin link are developer
  detail; move them behind a "Data sources" disclosure.
  Built: one h1 per page, card titles as h2 sized as before, and labelled export buttons. Still
  to do: card contrast, one time zone and the "Data sources" disclosure.

## Before going public

- Resolve the Open-Meteo terms question (commercial plan, or cache/self-host the data).
- Cold-start shell (B), an accessibility pass, a privacy note for "use my location", basic abuse limits
  on every API, and attribution for NWS, Open-Meteo and NOAA in the footer.
- Check radar tile terms.
