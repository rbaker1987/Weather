# Changelog

## Unreleased

### Added

- Screen readers get a tidy outline of each page (roadmap U6, first part): the place page has one h1 (the place name) instead of two, its card titles are h2 instead of h5, the subsections under them are h3, and the models page gets an h1 (hidden, since the page already shows its controls first) with its three sections as h2, and the home page's cards are h2 too. Headings keep their old sizes, so nothing looks different. The current temperature is no longer a heading. Each "Export as JPG" button now says what it exports (for example "Export radar map as JPG").
- Weather alerts explain themselves: what the level (warning, watch or advisory) means, the NWS "what to do" instructions, and the full alert text behind a "Full alert text" toggle.
- Roadmap plans Track U, usability fixes from a UI/UX review for weather novices and hobbyists.
- Roadmap plans Track N (model comparison as a mode on the meteogram page, replacing the models page chart) and Track P (GEFS and ECMWF ensemble plumes), and records that the app stays non-commercial.
- PR hand-off rules in `CLAUDE.md`: every PR handed to Ralph is out of draft, up to date with the base branch, passing CI and linked; plus usage pacing early in the week (#143).
- Active NWS alerts drawn on the place page's radar map, coloured by severity, with a "Weather alerts" layer toggle (#135).
- "Weather by index phase" on the climate analysis: temperature and precipitation anomalies for each teleconnection phase, with per-field counts, a permutation-test marker and a chance caveat (#135).
- Weekly `pip-audit` dependency audit in CI, also run on every PR (#135).
- Agent map in `CLAUDE.md`: which repo or shared agent handles each kind of work, and a changelog entry inside every PR (#134).
- Rule in `CLAUDE.md` to resolve review comments before a PR is merged or handed back: address each comment, mark each addressed review conversation resolved, and reply under comments in the PR's main conversation (#147).

### Changed

- The East Texas report and its home page card name the area as East Texas instead of "Tyler · Smith County area", matching the public weather page, at Ralph's request (Dec 23: "Yes, East Texas").
- The models page and the meteogram now fetch model data from Open-Meteo in the visitor's browser instead of on the server. Open-Meteo limits free use by the address a request comes from, and the host's address is shared with other apps, so the server's requests were often refused ("HTTP 429" on every model). The server now only says what to ask for (new `/api/model-comparison/request/` and `/api/meteogram/request/`), and `model_data.js` fetches the data and shapes it the way the server did, including the model agreement table. `/api/model-comparison/`, `/api/model-spread/` and `/api/meteogram/` still work for other callers.
- Phones, second pass: the meteogram leaves room for each panel's legend so legends no longer cover the charts, uses narrower side margins and hides the chart toolbar; the models page shows its model cards two across, gives the comparison chart a phone-sized height instead of about 80px, and shrinks the agreement table so each day fits; the place page's model table keeps the date in view while the models scroll sideways; and the East Texas and NM Mountains reports wrap long table text, so the travel and ski area columns no longer run off the screen (checked at 360 px wide).
- Phones: on the place page each NWS Daily day shows its day and night cards side by side instead of stacked (about half the scrolling), current conditions use a smaller background icon, the full model comparison button sits under its intro instead of over it, and the radar play bar spans the map with the color legend above it. Pages no longer scroll 4px sideways on phones, and the East Texas and NM Mountains reports get the same phone layout as the public weather pages (checked at 360 and 412 px wide).
- `CLAUDE.md` no longer says the shared agents aren't installed on the PC: they are linked in from a local clone, and cloud sessions do each shared agent's step themselves.
- Outside the US the place page shows one notice that the NWS does not cover the place, hides the NWS sections and leads with the model data, instead of an error in each NWS section.
- Navigation links are white on the blue bar (about 4.6:1 contrast instead of 2.5:1), and the footer names its data sources instead of a "Data refreshed" time that was only the page's render time.
- mypy is now a CI gate, and every module in `weather_app/weather` is annotated (#135).
- `views.py` is split into a `views/` package by page; tests are grouped by the module they cover (#135).
- The dev server checks TLS certificates against the OS store when `truststore` is installed; `WEATHER_TRUSTSTORE=0` turns it off (#135).
- `weather_app/staticfiles/` (the `collectstatic` output, rebuilt on every deploy) is no longer tracked in git (#136).
- `make test` runs the same pytest command as CI, and the `clear_cache.py` script, which never cleared a running server's cache, is removed (#137).
- Unused functions are removed from `weather.js`, which loads on every page (#138).
- `.gitattributes` checks text files out with LF, so a Windows checkout no longer shows hundreds of CRLF lint errors; the roadmap records #135 to #141 (#142).

### Fixed

- Model data no longer fails with "HTTP 429" after the climate normals load: normals fetch only the weeks around the requested days, one short request per year (about 60 Open-Meteo calls by its counting) instead of the whole 1991-2020 record at once (about 780, more than the free per-minute limit). The app server now runs with four threads and a 120 s timeout, so one slow upstream call no longer holds up the rest of a page (the place page's current conditions and hourly forecast waited behind it) or gets the server process killed after 30 s. Those kills were timeouts, not out-of-memory: the app uses about 110 MB of its 512 MB.
- The logo is drawn as outlines, so it is no longer clipped to "RALPH'S WEATHE" on systems without the Impact font.
- `/api/hourly_forecast/` answers 404 with `"unsupported": true` for places outside NWS coverage instead of a 500.
- `scripts/lint_all.sh` finds `diff-cover` on Windows: the venv folder it added to `PATH` starts with a drive letter (`C:/...`), whose colon split the entry, so the diff-coverage step always failed locally.
- Hourly feels-like was always empty because the apparent-temperature call used the wrong argument names (#135).
- Climate analysis weekly averages no longer use a field that is missing on more than one day of the week (#135).
- The East Texas and NM Mountains reports count their age in their own time zone, so an evening visit no longer calls a one-day-old report "2 days old" (#139).
- Hourly forecast sunrise and sunset are for the place's own day. In the Pacific time zone all year, and across the US in summer, the morning's sunrise was paired with the previous evening's sunset, so every hour got a night icon and the place page showed sunrise and sunset swapped. The page also looks up today's sunrise by the place's date instead of the UTC date (#140).
- Model verification on the models page counts a day as finished by the place's own date. On a US evening the server's UTC date is already the next day, so the unfinished day was scored from part of its observations (#141).
