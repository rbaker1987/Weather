// Model data fetched by the visitor's browser instead of the server.
//
// Open-Meteo limits free use by the address a request comes from. The app's host
// shares its outgoing address with other apps, so server-side model fetches were
// often refused (HTTP 429). The server now says what to ask for (URL, parameters,
// run time) and the browser asks Open-Meteo itself, from the visitor's own address.
//
// The shaping here mirrors the server code it replaces for the pages:
// ModelComparisonAPIView (precipitation types), model_spread.summarize_spread and
// meteogram.shape. Keep them in step.

(function () {
  'use strict';

  const MM_PER_INCH = 25.4;
  const MIN_HOURS_PER_DAY = 20;
  const TEMPERATURE_SPREAD_F = [3.0, 6.0];
  const PRECIPITATION_SPREAD_IN = [0.05, 0.25];
  const LEVEL_ORDER = { high: 0, moderate: 1, low: 2 };
  const METERS_TO_FEET = 3.28084;
  const SURFACE_FIELDS = [
    'temperature_2m',
    'dew_point_2m',
    'apparent_temperature',
    'relative_humidity_2m',
    'precipitation',
    'rain',
    'showers',
    'snowfall',
    'weather_code',
    'cloud_cover',
    'cloud_cover_low',
    'cloud_cover_mid',
    'cloud_cover_high',
    'pressure_msl',
    'wind_speed_10m',
    'wind_direction_10m',
    'wind_gusts_10m',
    'cape',
    'lifted_index',
    'freezing_level_height',
  ];
  const LEVELS = [
    1000, 975, 950, 925, 900, 850, 800, 700, 600, 500, 400, 300, 250, 200,
  ];
  const LEVEL_FIELDS = [
    'temperature',
    'relative_humidity',
    'wind_speed',
    'wind_direction',
  ];

  // Python's round(): it rounds the exact binary value, so 58.55 (stored as
  // 58.5499...) gives 58.5, and only true halves go to the even neighbour.
  // toFixed also works on the exact value but sends true halves up.
  function roundTo(value, digits) {
    // The exact decimal expansion shows whether the value is a true half.
    const expanded = Math.abs(value).toFixed(digits + 30);
    const rest = expanded.slice(expanded.indexOf('.') + 1 + digits);
    if (/^50*$/.test(rest)) {
      const factor = 10 ** digits;
      const floor = Math.floor(value * factor);
      return (floor % 2 === 0 ? floor : floor + 1) / factor;
    }
    return Number(value.toFixed(digits));
  }

  function median(sorted) {
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function queryString(params) {
    return new URLSearchParams(
      Object.entries(params).map(([key, value]) => [key, String(value)])
    ).toString();
  }

  // GET an Open-Meteo URL. Resolves to the JSON body; rejects with an Error whose
  // `status` is the HTTP status and `reason` Open-Meteo's own reason text, if any.
  async function getUpstream(url, params) {
    const response = await fetch(`${url}?${queryString(params)}`);
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      body = null;
    }
    if (!response.ok || (body && body.error)) {
      const error = new Error(`HTTP ${response.status}`);
      error.status = response.status;
      error.reason = body && body.reason ? String(body.reason) : '';
      throw error;
    }
    return body;
  }

  async function getJson(url) {
    const response = await fetch(url);
    let body = {};
    try {
      body = await response.json();
    } catch (err) {
      body = {};
    }
    return { response, body };
  }

  // ---- Model comparison (models page) ----

  function classifyPrecipitation(hourly) {
    const temps = hourly.temperature_2m || [];
    const precips = hourly.precipitation || [];
    if (!temps.length || !precips.length) {
      return;
    }
    const types = [];
    const ratios = [];
    for (let i = 0; i < precips.length; i++) {
      const temp = i < temps.length ? temps[i] : null;
      let type = 'rain';
      let ratio = 1.0;
      if (temp !== null && temp !== undefined) {
        if (temp < 28) {
          type = 'snow';
          ratio = 15.0;
        } else if (temp < 32) {
          type = 'sleet';
          ratio = 2.0;
        } else if (temp < 37) {
          type = 'freezing_rain';
          ratio = 0.3;
        }
      }
      types.push(type);
      ratios.push(ratio);
    }
    hourly.precip_type = types;
    hourly.snow_liquid_ratio = ratios;
  }

  async function fetchModel(plan) {
    if (plan.error) {
      return { name: plan.name, data: null, error: plan.error, skipped: null };
    }
    try {
      const data = await getUpstream(plan.url, plan.params);
      if (data && data.hourly) {
        classifyPrecipitation(data.hourly);
      }
      return {
        name: plan.name,
        data,
        error: null,
        skipped: null,
        run_time: plan.run_time || null,
      };
    } catch (err) {
      const error = err.status ? `HTTP ${err.status}` : 'Network error';
      return { name: plan.name, data: null, error, skipped: null };
    }
  }

  // Same result shape as /api/model-comparison/: {status, models: [...]}.
  async function loadComparison(lat, lon, models, forecastDays) {
    const query = queryString({
      latitude: lat,
      longitude: lon,
      models,
      forecast_days: forecastDays,
    });
    const { response, body } = await getJson(`/api/model-comparison/request/?${query}`);
    if (!response.ok || body.status !== 'success') {
      throw new Error(body.error || `HTTP ${response.status}`);
    }
    const results = await Promise.all(body.models.map(fetchModel));
    return { status: 'success', models: results };
  }

  // ---- Model agreement (mirrors weather/model_spread.py) ----

  function agreementLevel(spread, limits) {
    if (spread <= limits[0]) {
      return 'high';
    }
    if (spread <= limits[1]) {
      return 'moderate';
    }
    return 'low';
  }

  function dailyValues(hourly) {
    const times = hourly.time || [];
    const temps = hourly.temperature_2m || [];
    const precips = hourly.precipitation || [];
    const byDayTemp = new Map();
    const byDayPrecip = new Map();
    times.forEach((stamp, i) => {
      const day = String(stamp).slice(0, 10);
      if (i < temps.length && temps[i] !== null && temps[i] !== undefined) {
        if (!byDayTemp.has(day)) {
          byDayTemp.set(day, []);
        }
        byDayTemp.get(day).push(Number(temps[i]));
      }
      if (i < precips.length && precips[i] !== null && precips[i] !== undefined) {
        if (!byDayPrecip.has(day)) {
          byDayPrecip.set(day, []);
        }
        byDayPrecip.get(day).push(Number(precips[i]));
      }
    });
    const days = {};
    byDayTemp.forEach((values, day) => {
      if (values.length < MIN_HOURS_PER_DAY) {
        return;
      }
      const entry = { high: Math.max(...values), low: Math.min(...values) };
      const rain = byDayPrecip.get(day) || [];
      if (rain.length >= MIN_HOURS_PER_DAY) {
        entry.precip_in = rain.reduce((sum, v) => sum + v, 0) / MM_PER_INCH;
      }
      days[day] = entry;
    });
    return days;
  }

  function summarize(values, limits, digits) {
    const names = Object.keys(values);
    const ordered = names.map((name) => values[name]).sort((a, b) => a - b);
    const mid = median(ordered);
    const spread = ordered[ordered.length - 1] - ordered[0];
    const level = agreementLevel(spread, limits);
    let outlier = null;
    if (level !== 'high') {
      let best = -1;
      names.forEach((name) => {
        const distance = Math.abs(values[name] - mid);
        if (distance > best) {
          best = distance;
          outlier = name;
        }
      });
    }
    return {
      min: roundTo(ordered[0], digits),
      median: roundTo(mid, digits),
      max: roundTo(ordered[ordered.length - 1], digits),
      spread: roundTo(spread, digits),
      agreement: level,
      outlier,
      models: names.length,
    };
  }

  function summarizeSpread(results) {
    const perModel = {};
    const failed = {};
    const skipped = [];
    results.forEach((result) => {
      const name = result.name || '?';
      if (result.skipped) {
        skipped.push(name);
        return;
      }
      const hourly = (result.data || {}).hourly;
      if (result.error || !hourly) {
        failed[name] = String(result.error || 'No data');
        return;
      }
      perModel[name] = dailyValues(hourly);
    });

    const allDays = Array.from(
      new Set(Object.values(perModel).flatMap((days) => Object.keys(days)))
    ).sort();
    const rows = [];
    allDays.forEach((day) => {
      const row = { date: day };
      const levels = [];
      [
        ['high', 'high', TEMPERATURE_SPREAD_F, 1],
        ['low', 'low', TEMPERATURE_SPREAD_F, 1],
        ['precip', 'precip_in', PRECIPITATION_SPREAD_IN, 2],
      ].forEach(([key, source, limits, digits]) => {
        const values = {};
        Object.entries(perModel).forEach(([name, days]) => {
          if (days[day] && source in days[day]) {
            values[name] = days[day][source];
          }
        });
        if (Object.keys(values).length < 2) {
          return;
        }
        row[key] = summarize(values, limits, digits);
        levels.push(row[key].agreement);
      });
      if (!levels.length) {
        return;
      }
      row.models = Math.max(
        ...['high', 'low', 'precip']
          .filter((key) => key in row)
          .map((key) => row[key].models)
      );
      row.agreement = levels.reduce((worst, level) =>
        LEVEL_ORDER[level] > LEVEL_ORDER[worst] ? level : worst
      );
      rows.push(row);
    });

    return {
      days: rows,
      models_used: Object.keys(perModel).sort(),
      models_failed: failed,
      models_skipped: skipped,
    };
  }

  // ---- Meteogram (mirrors weather/meteogram.py shape) ----

  function hasData(values) {
    return values.some((value) => value !== null && value !== undefined);
  }

  function isoHour(seconds) {
    // Same form as the server's runs and times: 2026-12-23T12:00Z.
    return `${new Date(seconds * 1000).toISOString().slice(0, 16)}Z`;
  }

  function shapeMeteogram(payload, plan) {
    const hourly = payload.hourly;
    const units = payload.hourly_units || {};
    const times = hourly.time || [];
    const start = Math.floor(Date.parse(plan.run) / 1000);
    const end = start + plan.forecast_hours * 3600;
    let keep = [];
    times.forEach((t, i) => {
      if (start <= t && t <= end) {
        keep.push(i);
      }
    });

    let series = {};
    Object.entries(hourly).forEach(([key, values]) => {
      if (key !== 'time' && Array.isArray(values)) {
        series[key] = keep.map((i) => (i < values.length ? values[i] : null));
      }
    });
    let last = -1;
    Object.values(series).forEach((values) => {
      values.forEach((v, i) => {
        if (v !== null && v !== undefined && i > last) {
          last = i;
        }
      });
    });
    if (last < 0) {
      const error = new Error(`${plan.model} has no data here for the ${plan.run} run`);
      error.status = 404;
      throw error;
    }
    keep = keep.slice(0, last + 1);
    const cut = {};
    Object.entries(series).forEach(([key, values]) => {
      cut[key] = values.slice(0, last + 1);
    });
    series = cut;

    const surface = {};
    SURFACE_FIELDS.forEach((field) => {
      if (field in series && hasData(series[field])) {
        surface[field] = series[field];
      }
    });
    const surfaceUnits = {};
    Object.keys(surface).forEach((field) => {
      surfaceUnits[field] = field in units ? units[field] : null;
    });
    if ('freezing_level_height' in surface) {
      surface.freezing_level_height = surface.freezing_level_height.map((v) =>
        v === null || v === undefined ? null : roundTo(v * METERS_TO_FEET, 0)
      );
      surfaceUnits.freezing_level_height = 'ft';
    }

    const profiles = {};
    const levelUnits = {};
    const levels = [];
    LEVELS.forEach((level) => {
      let found = false;
      LEVEL_FIELDS.forEach((field) => {
        const key = `${field}_${level}hPa`;
        if (key in series && hasData(series[key])) {
          profiles[field] = profiles[field] || {};
          profiles[field][String(level)] = series[key];
          if (!(field in levelUnits)) {
            levelUnits[field] = key in units ? units[key] : null;
          }
          found = true;
        }
      });
      if (found) {
        levels.push(level);
      }
    });

    const elevation = payload.elevation;
    return {
      status: 'success',
      model: plan.model,
      model_id: plan.model_id,
      run: plan.run,
      latest: plan.latest,
      source: plan.latest ? 'forecast' : 'archive',
      latitude: payload.latitude ?? null,
      longitude: payload.longitude ?? null,
      elevation_ft:
        elevation === null || elevation === undefined
          ? null
          : roundTo(elevation * METERS_TO_FEET, 0),
      timezone: payload.timezone ?? null,
      timezone_abbreviation: payload.timezone_abbreviation ?? null,
      utc_offset_seconds: payload.utc_offset_seconds ?? null,
      times: keep.map((i) => isoHour(times[i])),
      hours: keep.map((i) => Math.floor((times[i] - start) / 3600)),
      surface,
      levels,
      profiles,
      units: { surface: surfaceUnits, levels: levelUnits },
      missing: SURFACE_FIELDS.filter((field) => !(field in surface)),
    };
  }

  // Resolves to {status, body} like the old /api/meteogram/ answer: status is the
  // HTTP-style status (200 on success) and body has `status` and data or `error`.
  async function loadMeteogram(query, requestUrl) {
    const planned = await getJson(`${requestUrl}?${queryString(query)}`);
    if (!planned.response.ok || planned.body.status !== 'success') {
      return { status: planned.response.status, body: planned.body };
    }
    const plan = planned.body;
    let payload;
    try {
      payload = await getUpstream(plan.url, plan.params);
    } catch (err) {
      const reason = (err.reason || '').toLowerCase();
      if (reason.includes('not available')) {
        return {
          status: 404,
          body: {
            status: 'error',
            error:
              `Open-Meteo has no ${plan.model} ${plan.run} run in its archive ` +
              '(it may not be archived yet, or the archive has a gap)',
          },
        };
      }
      if (reason.includes('no data is available for this location')) {
        return {
          status: 404,
          body: {
            status: 'error',
            error: `${plan.model} does not cover this location`,
          },
        };
      }
      if (err.status === 429) {
        return {
          status: 429,
          body: { status: 'error', error: 'The model data service is busy' },
        };
      }
      return {
        status: 502,
        body: {
          status: 'error',
          error: err.status
            ? 'The model data service returned an error'
            : 'The model data service is unavailable',
        },
      };
    }
    if (!payload || typeof payload.hourly !== 'object' || payload.hourly === null) {
      return {
        status: 502,
        body: {
          status: 'error',
          error: 'The model data service returned no hourly data',
        },
      };
    }
    try {
      return { status: 200, body: shapeMeteogram(payload, plan) };
    } catch (err) {
      return {
        status: err.status || 502,
        body: { status: 'error', error: err.message },
      };
    }
  }

  window.ModelData = {
    loadComparison,
    summarizeSpread,
    loadMeteogram,
    shapeMeteogram,
    classifyPrecipitation,
    roundTo,
  };
})();
