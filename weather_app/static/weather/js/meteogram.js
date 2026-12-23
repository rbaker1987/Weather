// Model meteogram page. Loads one model run for the place (the browser fetches it
// from Open-Meteo; see model_data.js) and draws it as stacked panels on one time
// axis, in the place's local time. Nothing is fetched until the user presses Run,
// unless the URL already names a model (a shared view); the URL is then updated so
// the view can be bookmarked or shared.
(function () {
  'use strict';

  const root = document.getElementById('meteogram');
  if (!root) {
    return;
  }

  const form = document.getElementById('meteogramForm');
  const modelSelect = document.getElementById('meteogramModel');
  const runSelect = document.getElementById('meteogramRun');
  const runText = document.getElementById('meteogramRunText');
  const submit = document.getElementById('meteogramSubmit');
  const runsNote = document.getElementById('meteogramRunsNote');
  const statusBox = document.getElementById('meteogramStatus');
  const result = document.getElementById('meteogramResult');
  const runLabel = document.getElementById('meteogramRunLabel');
  const details = document.getElementById('meteogramDetails');
  const chart = document.getElementById('meteogramChart');
  const missingNote = document.getElementById('meteogramMissing');
  const trendSelect = document.getElementById('meteogramTrend');

  const DEFAULT_RANGE_HOURS = 72;
  const PANEL_HEIGHT = 170;
  // Below this screen width the figure uses its phone layout.
  const NARROW_WIDTH = 576;
  // Extra height above each panel on a phone, for a legend that wraps.
  const NARROW_LEGEND_ROOM = 44;
  const COMPASS = [
    'N',
    'NNE',
    'NE',
    'ENE',
    'E',
    'ESE',
    'SE',
    'SSE',
    'S',
    'SSW',
    'SW',
    'WSW',
    'W',
    'WNW',
    'NW',
    'NNW',
  ];
  const FIELD_NAMES = {
    temperature_2m: 'temperature',
    dew_point_2m: 'dewpoint',
    apparent_temperature: 'feels-like temperature',
    relative_humidity_2m: 'humidity',
    precipitation: 'precipitation',
    rain: 'rain',
    showers: 'showers',
    snowfall: 'snowfall',
    cloud_cover: 'total cloud',
    cloud_cover_low: 'low cloud',
    cloud_cover_mid: 'mid cloud',
    cloud_cover_high: 'high cloud',
    pressure_msl: 'sea-level pressure',
    wind_speed_10m: 'wind speed',
    wind_direction_10m: 'wind direction',
    wind_gusts_10m: 'wind gusts',
    cape: 'CAPE',
    lifted_index: 'lifted index',
    freezing_level_height: 'freezing level',
  };

  let current = null; // { x: [...local times], hours: [...] } of the drawn run
  let currentData = null; // the API payload of the drawn run
  let trendRuns = []; // payloads of earlier runs drawn over it, newest first

  // ---- small helpers -------------------------------------------------------

  function pad(value) {
    return String(value).padStart(2, '0');
  }

  function formatter(timeZone, options) {
    try {
      return new Intl.DateTimeFormat('en-US', { timeZone, ...options });
    } catch (err) {
      return new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', ...options });
    }
  }

  // Plotly date axes have no time zones, so plot local wall-clock strings.
  function wallClock(timeZone) {
    const fmt = formatter(timeZone, {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    });
    return function (iso) {
      const parts = {};
      fmt.formatToParts(new Date(iso)).forEach((part) => {
        parts[part.type] = part.value;
      });
      return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
    };
  }

  // When clocks fall back, an hour repeats; nudge the repeat by 30 seconds so its
  // bars do not stack onto the first one and lines do not double back.
  function localTimes(isoTimes, timeZone) {
    const toLocal = wallClock(timeZone);
    const seen = new Set();
    return isoTimes.map((iso) => {
      let stamp = toLocal(iso);
      if (seen.has(stamp)) {
        stamp += ':30';
      }
      seen.add(stamp);
      return stamp;
    });
  }

  function shortRunLabel(iso) {
    const date = new Date(iso);
    const day = formatter('UTC', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    }).format(date);
    return `${pad(date.getUTCHours())}Z ${day}`;
  }

  // The browser's short name for the zone (CST), not Open-Meteo's "GMT-6".
  function zoneName(timeZone, iso) {
    const part = formatter(timeZone, { timeZoneName: 'short' })
      .formatToParts(new Date(iso))
      .find((p) => p.type === 'timeZoneName');
    return part ? part.value : timeZone;
  }

  // "12Z Sun, Nov 30 (Sun, 6 AM CST)"
  function fullRunLabel(iso, timeZone) {
    const local = formatter(timeZone, {
      weekday: 'short',
      hour: 'numeric',
      timeZoneName: 'short',
    }).format(new Date(iso));
    return `${shortRunLabel(iso)} (${local})`;
  }

  function hasData(values) {
    return Array.isArray(values) && values.some((v) => v !== null && v !== undefined);
  }

  function addSeries(a, b) {
    if (!a) {
      return b;
    }
    if (!b) {
      return a;
    }
    return a.map((v, i) =>
      v === null && b[i] === null ? null : (v || 0) + (b[i] || 0)
    );
  }

  function runningTotal(values) {
    let total = 0;
    return values.map((v) => {
      total += v || 0;
      return Math.round(total * 100) / 100;
    });
  }

  function compass(degrees) {
    return COMPASS[Math.round((((degrees % 360) + 360) % 360) / 22.5) % 16];
  }

  function showStatus(kind, message) {
    statusBox.replaceChildren();
    if (!kind) {
      return;
    }
    const box = document.createElement('div');
    box.className =
      kind === 'error' ? 'alert alert-warning mb-0' : 'alert alert-light border mb-0';
    if (kind === 'loading') {
      const spinner = document.createElement('span');
      spinner.className = 'spinner-border spinner-border-sm me-2';
      spinner.setAttribute('role', 'status');
      box.appendChild(spinner);
    }
    box.appendChild(document.createTextNode(message));
    statusBox.appendChild(box);
  }

  // ---- panels --------------------------------------------------------------

  function line(name, y, color, extra) {
    return {
      type: 'scatter',
      mode: 'lines',
      name,
      y,
      line: { color, width: 2, ...((extra && extra.line) || {}) },
      hovertemplate: `%{y}${(extra && extra.unit) || ''}`,
      ...(extra && extra.trace),
    };
  }

  function bar(name, y, color, unit) {
    return {
      type: 'bar',
      name,
      y,
      marker: { color },
      hovertemplate: `%{y:.2f}${unit}`,
    };
  }

  function buildPanels(surface) {
    const s = surface;
    const panels = [];

    const temperature = [];
    if (hasData(s.temperature_2m)) {
      temperature.push(
        line('Temperature', s.temperature_2m, '#d62728', { unit: '°F' })
      );
    }
    if (hasData(s.dew_point_2m)) {
      temperature.push(line('Dewpoint', s.dew_point_2m, '#2ca02c', { unit: '°F' }));
    }
    if (hasData(s.apparent_temperature)) {
      temperature.push(
        line('Feels like', s.apparent_temperature, '#ff7f0e', {
          unit: '°F',
          line: { dash: 'dot', width: 1.5 },
        })
      );
    }
    if (temperature.length) {
      panels.push({
        title: 'Temperature',
        unit: '°F',
        weight: 1.3,
        traces: temperature,
        refLines: [{ y: 32, color: '#1f77b4' }],
      });
    }

    if (hasData(s.precipitation)) {
      const precipitation = [];
      const rain = addSeries(s.rain, s.showers);
      if (hasData(rain)) {
        const frozen = s.precipitation.map((v, i) =>
          v === null
            ? null
            : Math.max(0, Math.round((v - (rain[i] || 0)) * 1000) / 1000)
        );
        precipitation.push(bar('Rain', rain, '#1f77b4', ' in'));
        if (frozen.some((v) => v > 0.004)) {
          precipitation.push(bar('Snow and ice (liquid)', frozen, '#9467bd', ' in'));
        }
      } else {
        precipitation.push(bar('Precipitation', s.precipitation, '#1f77b4', ' in'));
      }
      const secondary = [
        line('Total precipitation', runningTotal(s.precipitation), '#17becf', {
          unit: ' in',
          line: { width: 1.5 },
        }),
      ];
      if (hasData(s.snowfall) && s.snowfall.some((v) => v > 0)) {
        secondary.push(
          line('Total snowfall', runningTotal(s.snowfall), '#9467bd', {
            unit: ' in of snow',
            line: { dash: 'dash', width: 1.5 },
          })
        );
      }
      panels.push({
        title: 'Precipitation',
        unit: 'in / hour',
        weight: 1,
        // Anchored at zero, so a dry run shows a flat floor rather than a -1..1 axis.
        range: [0, Math.max(0.1, ...s.precipitation.filter((v) => v !== null)) * 1.15],
        traces: precipitation,
        secondary: { unit: 'total in', traces: secondary },
      });
    }

    const layers = [
      ['High cloud', s.cloud_cover_high, 'rgba(116, 192, 252, 0.45)'],
      ['Mid cloud', s.cloud_cover_mid, 'rgba(134, 142, 150, 0.45)'],
      ['Low cloud', s.cloud_cover_low, 'rgba(52, 58, 64, 0.45)'],
    ].filter(([, values]) => hasData(values));
    if (!layers.length && hasData(s.cloud_cover)) {
      layers.push(['Total cloud', s.cloud_cover, 'rgba(134, 142, 150, 0.45)']);
    }
    if (layers.length) {
      panels.push({
        title: 'Cloud cover',
        unit: '%',
        weight: 0.8,
        range: [0, 100],
        traces: layers.map(([name, values, color]) =>
          line(name, values, color.replace('0.45', '1'), {
            unit: '%',
            line: { width: 1 },
            trace: { fill: 'tozeroy', fillcolor: color },
          })
        ),
      });
    }

    if (hasData(s.wind_speed_10m) || hasData(s.wind_gusts_10m)) {
      const wind = [];
      if (hasData(s.wind_speed_10m)) {
        wind.push(line('Wind', s.wind_speed_10m, '#1f77b4', { unit: ' mph' }));
      }
      if (hasData(s.wind_gusts_10m)) {
        wind.push(
          line('Gusts', s.wind_gusts_10m, '#ff7f0e', {
            unit: ' mph',
            line: { dash: 'dot' },
          })
        );
      }
      const peak = Math.max(
        10,
        ...(s.wind_gusts_10m || s.wind_speed_10m).filter((v) => v !== null)
      );
      const top = Math.ceil(peak * 1.25);
      if (hasData(s.wind_direction_10m)) {
        wind.push(windArrows(s.wind_direction_10m, peak * 1.12));
      }
      panels.push({
        title: 'Wind',
        unit: 'mph',
        weight: 1,
        range: [0, top],
        traces: wind,
      });
    }

    if (hasData(s.pressure_msl)) {
      panels.push({
        title: 'Sea-level pressure',
        unit: 'hPa',
        weight: 0.7,
        traces: [line('Pressure', s.pressure_msl, '#8c564b', { unit: ' hPa' })],
      });
    }

    if (hasData(s.cape) || hasData(s.lifted_index)) {
      const primary = [];
      if (hasData(s.cape)) {
        primary.push(
          line('CAPE', s.cape, '#e377c2', {
            unit: ' J/kg',
            line: { width: 1 },
            trace: { fill: 'tozeroy', fillcolor: 'rgba(227, 119, 194, 0.35)' },
          })
        );
      }
      const lifted = hasData(s.lifted_index)
        ? [line('Lifted index', s.lifted_index, '#17becf', { unit: '' })]
        : [];
      panels.push({
        title: 'Instability',
        unit: primary.length ? 'CAPE J/kg' : 'lifted index',
        weight: 0.8,
        // Keep a quiet day looking quiet: CAPE near zero would otherwise auto-scale.
        range: primary.length
          ? [0, Math.max(100, ...s.cape.filter((v) => v !== null)) * 1.1]
          : null,
        traces: primary.length ? primary : lifted,
        secondary:
          primary.length && lifted.length
            ? { unit: 'lifted index', traces: lifted }
            : null,
      });
    }
    return panels;
  }

  // Arrows point where the wind blows to, every few hours along the top of the panel.
  function windArrows(directions, y) {
    const step = Math.max(3, Math.ceil(directions.length / 60));
    const keep = directions.map((d, i) => (i % step === 0 && d !== null ? d : null));
    return {
      type: 'scatter',
      mode: 'markers',
      name: 'Direction',
      y: keep.map((d) => (d === null ? null : y)),
      customdata: keep.map((d) =>
        d === null ? '' : `${compass(d)} (${Math.round(d)}°)`
      ),
      marker: {
        symbol: 'arrow',
        size: 11,
        color: '#495057',
        angle: keep.map((d) => (d === null ? 0 : (d + 180) % 360)),
      },
      hovertemplate: 'from %{customdata}',
    };
  }

  // ---- time-height cross-section -------------------------------------------

  // Dry air stays clear; humid layers (likely cloud) shade from light to deep green.
  const HUMIDITY_SCALE = [
    [0, 'rgba(255,255,255,0)'],
    [0.5, 'rgba(255,255,255,0)'],
    [0.7, '#c7e9c0'],
    [0.85, '#74c476'],
    [0.95, '#238b45'],
    [1, '#00441b'],
  ];
  const STANDARD_LEVELS = [1000, 925, 850, 700, 500, 400, 300, 250, 200];
  const ARROW_LEVELS = [925, 850, 700, 500, 400, 300, 250, 200];

  function levelGrid(levels, profiles, field, length) {
    return levels.map(
      (level) => (profiles[field] || {})[String(level)] || new Array(length).fill(null)
    );
  }

  function hasLevelData(levels, profiles, field) {
    return levels.some((level) => hasData((profiles[field] || {})[String(level)]));
  }

  // Humidity shading, temperature contours with a bold 32°F line, and wind arrows by
  // pressure level, on the same time axis as the surface panels. Levels are hPa.
  function crossSection(data, x) {
    const levels = data.levels || [];
    const profiles = data.profiles || {};
    if (levels.length < 2) {
      return null;
    }
    const traces = [];
    if (hasLevelData(levels, profiles, 'relative_humidity')) {
      traces.push({
        type: 'heatmap',
        name: 'Humidity',
        y: levels,
        z: levelGrid(levels, profiles, 'relative_humidity', x.length),
        zmin: 0,
        zmax: 100,
        colorscale: HUMIDITY_SCALE,
        zsmooth: 'best',
        colorbar: {
          title: { text: 'RH %' },
          thickness: 10,
          tickvals: [50, 70, 85, 100],
        },
        hovertemplate: '%{y} hPa humidity %{z:.0f}%',
        showlegend: false,
      });
    }
    if (hasLevelData(levels, profiles, 'temperature')) {
      const temperature = levelGrid(levels, profiles, 'temperature', x.length);
      traces.push({
        type: 'contour',
        name: 'Temperature (°F)',
        y: levels,
        z: temperature,
        showscale: false,
        colorscale: [
          [0, '#c0392b'],
          [1, '#c0392b'],
        ],
        contours: {
          coloring: 'lines',
          showlabels: true,
          start: -100,
          end: 120,
          size: 10,
          labelfont: { size: 9, color: '#c0392b' },
        },
        line: { width: 1 },
        hoverinfo: 'skip',
        showlegend: true,
      });
      traces.push({
        type: 'contour',
        name: '32°F',
        y: levels,
        z: temperature,
        showscale: false,
        colorscale: [
          [0, '#0d6efd'],
          [1, '#0d6efd'],
        ],
        contours: { coloring: 'lines', start: 32, end: 32, size: 1 },
        line: { width: 3 },
        hoverinfo: 'skip',
        showlegend: true,
      });
    }
    if (hasLevelData(levels, profiles, 'wind_direction')) {
      traces.push(levelArrows(levels, profiles, x));
    }
    if (!traces.length) {
      return null;
    }
    const highest = Math.min(...levels);
    const lowest = Math.max(...levels);
    const ticks = STANDARD_LEVELS.filter((l) => l >= highest && l <= lowest);
    return {
      title: 'Upper air',
      unit: 'pressure (hPa)',
      weight: 1.8,
      traces,
      // Pressure falls with height: a reversed log axis puts the ground at the bottom.
      axis: {
        type: 'log',
        range: [Math.log10(lowest * 1.03), Math.log10(highest * 0.94)],
        tickvals: ticks,
        ticktext: ticks.map(String),
      },
    };
  }

  // Wind arrows every few hours, colored by speed (jet streaks stand out). Only the
  // standard levels get arrows, so the closely spaced low levels do not pile up.
  function levelArrows(levels, profiles, x) {
    const step = x.length > 96 ? 6 : 3;
    const arrowLevels = levels.filter((level) => ARROW_LEVELS.includes(level));
    const points = { x: [], y: [], angle: [], color: [], text: [] };
    for (let i = 0; i < x.length; i += step) {
      arrowLevels.forEach((level) => {
        const direction = ((profiles.wind_direction || {})[String(level)] || [])[i];
        const speed = ((profiles.wind_speed || {})[String(level)] || [])[i];
        if (direction === null || direction === undefined) {
          return;
        }
        const known = speed !== null && speed !== undefined;
        points.x.push(x[i]);
        points.y.push(level);
        points.angle.push((direction + 180) % 360);
        points.color.push(known ? speed : 0);
        points.text.push(
          `${level} hPa wind from ${compass(direction)}` +
            (known ? ` at ${Math.round(speed)} mph` : '')
        );
      });
    }
    return {
      type: 'scatter',
      mode: 'markers',
      name: 'Wind by level',
      x: points.x,
      y: points.y,
      customdata: points.text,
      marker: {
        symbol: 'arrow',
        size: 9,
        angle: points.angle,
        color: points.color,
        cmin: 0,
        cmax: 120,
        colorscale: [
          [0, '#6c757d'],
          [0.4, '#fd7e14'],
          [1, '#b02a37'],
        ],
        line: { width: 0 },
      },
      hovertemplate: '%{customdata}',
    };
  }

  // ---- layout --------------------------------------------------------------

  function isNarrow() {
    // The chart can still be hidden when the figure is built, so go by the screen.
    return window.matchMedia(`(max-width: ${NARROW_WIDTH - 0.02}px)`).matches;
  }

  function axisName(index) {
    return index === 1 ? 'yaxis' : `yaxis${index}`;
  }

  function axisRef(index) {
    return index === 1 ? 'y' : `y${index}`;
  }

  function buildFigure(panels, x) {
    const totalWeight = panels.reduce((sum, p) => sum + p.weight, 0);
    // On a phone each panel's legend wraps onto two or three rows, so every panel
    // gets that much more room above it, and the side margins shrink.
    const legendRoom = isNarrow() ? NARROW_LEGEND_ROOM : 0;
    const plotHeight = totalWeight * PANEL_HEIGHT + 40 + panels.length * legendRoom;
    const gap = (0.045 * (totalWeight * PANEL_HEIGHT + 40) + legendRoom) / plotHeight;
    const usable = 1 - gap * (panels.length - 1);
    const traces = [];
    const shapes = [];
    const layout = {
      height: Math.round(plotHeight + 80 + legendRoom),
      margin: isNarrow()
        ? { l: 44, r: 44, t: 30 + legendRoom, b: 50 }
        : { l: 64, r: 64, t: 30, b: 50 },
      hovermode: 'x unified',
      barmode: 'stack',
      bargap: 0.15,
      // Plotly sizes legends with this font, so give it the page's real one; with
      // 'inherit' it measures a narrower font and clips the last legend entry.
      font: { family: window.getComputedStyle(chart).fontFamily, size: 12 },
      paper_bgcolor: 'rgba(0,0,0,0)',
      plot_bgcolor: 'rgba(0,0,0,0)',
    };

    let top = 1;
    let axis = 0;
    let lastPrimary = 'y';
    panels.forEach((panel, index) => {
      const height = (panel.weight / totalWeight) * usable;
      const domain = [Math.max(0, top - height), top];
      // Each panel has its own legend above it, titled with the panel name, so the
      // title and the series names share one row and wrap together on narrow screens.
      const legend = index === 0 ? 'legend' : `legend${index + 1}`;
      layout[legend] = {
        orientation: 'h',
        x: 0,
        xanchor: 'left',
        y: domain[1],
        yanchor: 'bottom',
        bgcolor: 'rgba(0,0,0,0)',
        font: { size: isNarrow() ? 10 : 11 },
        title: { text: `<b>${panel.title}</b>`, font: { size: isNarrow() ? 11 : 12 } },
        traceorder: 'normal', // one row: legend groups would otherwise each start a row
      };
      axis += 1;
      const primary = axis;
      lastPrimary = axisRef(primary);
      layout[axisName(primary)] = {
        domain,
        title: { text: panel.unit, font: { size: 11 } },
        fixedrange: true,
        zeroline: false,
        gridcolor: 'rgba(128,128,128,0.2)',
        ...(panel.range ? { range: panel.range } : {}),
        ...(panel.axis || {}),
      };
      panel.traces.forEach((trace) => {
        const placed = { x, ...trace, xaxis: 'x', yaxis: axisRef(primary), legend };
        if (trace.colorbar) {
          // A colorbar sits beside its own panel, not the whole figure.
          placed.colorbar = {
            ...trace.colorbar,
            x: 1.01,
            xanchor: 'left',
            y: (domain[0] + domain[1]) / 2,
            yanchor: 'middle',
            len: domain[1] - domain[0],
          };
        }
        traces.push(placed);
      });
      if (panel.secondary) {
        axis += 1;
        layout[axisName(axis)] = {
          overlaying: axisRef(primary),
          side: 'right',
          title: { text: panel.secondary.unit, font: { size: 11 } },
          fixedrange: true,
          showgrid: false,
          zeroline: false,
          rangemode: 'tozero',
        };
        panel.secondary.traces.forEach((trace) =>
          traces.push({ x, ...trace, xaxis: 'x', yaxis: axisRef(axis), legend })
        );
      }
      (panel.refLines || []).forEach((ref) =>
        shapes.push({
          type: 'line',
          xref: 'paper',
          x0: 0,
          x1: 1,
          yref: axisRef(primary),
          y0: ref.y,
          y1: ref.y,
          line: { color: ref.color, width: 1, dash: 'dash' },
        })
      );
      top = domain[0] - gap;
    });

    // Light lines at each local midnight make days easy to pick out.
    x.forEach((stamp) => {
      if (stamp.endsWith(' 00:00')) {
        shapes.push({
          type: 'line',
          xref: 'x',
          x0: stamp,
          x1: stamp,
          yref: 'paper',
          y0: 0,
          y1: 1,
          line: { color: 'rgba(128,128,128,0.35)', width: 1 },
          layer: 'below',
        });
      }
    });

    layout.xaxis = {
      type: 'date',
      anchor: lastPrimary,
      tickformat: '%a %-d<br>%-I %p',
      hoverformat: '%a %b %-d, %-I:%M %p',
      showspikes: true,
      spikemode: 'across',
      spikesnap: 'cursor',
      spikethickness: 1,
      spikecolor: '#888',
      gridcolor: 'rgba(128,128,128,0.2)',
    };
    layout.shapes = shapes;
    return { traces, layout };
  }

  function setRange(hours) {
    if (!current) {
      return;
    }
    const { x } = current;
    let end = x.length - 1;
    if (hours > 0) {
      const index = current.hours.findIndex((h) => h >= hours);
      if (index > 0) {
        end = index;
      }
    }
    window.Plotly.relayout(chart, { 'xaxis.range': [x[0], x[end]] });
    document.querySelectorAll('[data-range-hours]').forEach((button) => {
      button.setAttribute(
        'aria-pressed',
        String(Number(button.dataset.rangeHours) === hours)
      );
    });
  }

  // ---- earlier runs (trend) ------------------------------------------------

  // Earlier runs of the same model, drawn faintly over the current run so a shift
  // between runs stands out. Newest first; older runs are fainter.
  function addTrend(panels, x, timeZone) {
    if (!trendRuns.length) {
      return;
    }
    const start = x[0];
    const temperature = panels.find((panel) => panel.title === 'Temperature');
    const precipitation = panels.find((panel) => panel.title === 'Precipitation');
    // One legend entry stands for all earlier runs (and toggles them together); the
    // runs themselves stay out of the legend and are named in the hover instead.
    const key = {
      type: 'scatter',
      mode: 'lines',
      name: 'Earlier runs (fainter = older)',
      x: [null],
      y: [null],
      line: { color: '#d62728', width: 1 },
      opacity: 0.6,
      legendgroup: 'earlier',
      hoverinfo: 'skip',
    };
    if (temperature) {
      temperature.traces.push(key);
    } else if (precipitation && precipitation.secondary) {
      precipitation.secondary.traces.push({
        ...key,
        line: { color: '#17becf', width: 1 },
      });
    }
    trendRuns.forEach((earlier, index) => {
      const times = localTimes(earlier.times, timeZone);
      const keep = times.map((t, i) => (t >= start ? i : -1)).filter((i) => i >= 0);
      const ex = keep.map((i) => times[i]);
      const label = shortRunLabel(earlier.run);
      const opacity = 0.75 - (index * 0.5) / Math.max(1, trendRuns.length - 1);
      const group = { legendgroup: 'earlier', showlegend: false };
      const surface = earlier.surface || {};
      if (temperature && hasData(surface.temperature_2m)) {
        temperature.traces.push({
          ...line(
            label,
            keep.map((i) => surface.temperature_2m[i]),
            '#d62728',
            {
              unit: '°F',
              line: { width: 1 },
            }
          ),
          x: ex,
          opacity,
          ...group,
        });
      }
      if (precipitation && precipitation.secondary && hasData(surface.precipitation)) {
        // Totals count from the current run's start, so every run covers the same hours.
        precipitation.secondary.traces.push({
          ...line(
            `${label} total`,
            runningTotal(keep.map((i) => surface.precipitation[i])),
            '#17becf',
            { unit: ' in', line: { width: 1 } }
          ),
          x: ex,
          opacity,
          ...group,
        });
      }
    });
  }

  let trendRequest = 0;

  // Earlier runs fetched on this page, so switching Last 4 -> Off -> Last 4 costs
  // no extra calls against the per-hour limit. Keyed by model and run.
  const trendCache = new Map();

  function fetchEarlierRun(model, run) {
    const key = `${model}|${run}`;
    if (trendCache.has(key)) {
      return Promise.resolve(trendCache.get(key));
    }
    const params = new URLSearchParams({
      latitude: root.dataset.latitude,
      longitude: root.dataset.longitude,
      model,
      run,
    });
    return window.ModelData.loadMeteogram(
      Object.fromEntries(params),
      root.dataset.requestUrl
    )
      .then((answer) =>
        answer.status === 200 ? answer.body : Promise.reject(new Error(answer.status))
      )
      .then((body) => {
        if (body.status === 'success') {
          trendCache.set(key, body);
        }
        return body;
      });
  }

  async function loadTrend(count) {
    const request = ++trendRequest;
    trendRuns = [];
    if (!currentData) {
      // Nothing drawn (yet, or the last load failed): there is nothing to compare.
      trendSelect.value = '0';
      return;
    }
    updateTrendUrl(count);
    if (!count) {
      render(currentData, true);
      return;
    }
    const base = currentData;
    showStatus('loading', `Loading ${count} earlier ${base.model} runs.`);
    try {
      const listed = await fetch(
        `${root.dataset.runsUrl}?model=${encodeURIComponent(base.model)}`
      ).then((response) => response.json().then((body) => ({ response, body })));
      if (!listed.response.ok || listed.body.status !== 'success') {
        throw new Error('runs list unavailable');
      }
      const earlier = (listed.body.runs || [])
        .map((run) => run.run)
        .filter((run) => run < base.run)
        .slice(0, count);
      const results = await Promise.allSettled(
        earlier.map((run) => fetchEarlierRun(base.model, run))
      );
      if (request !== trendRequest || currentData !== base) {
        return;
      }
      // A run counts only if it has something to draw: some archived runs are
      // incomplete (no temperature or precipitation at all).
      trendRuns = results
        .filter((outcome) => outcome.status === 'fulfilled')
        .map((outcome) => outcome.value)
        .filter(
          (body) =>
            body.status === 'success' &&
            (hasData((body.surface || {}).temperature_2m) ||
              hasData((body.surface || {}).precipitation))
        );
      const missed = earlier.length - trendRuns.length;
      if (!earlier.length) {
        showStatus('error', `No earlier ${base.model} runs are listed for this run.`);
      } else if (missed) {
        showStatus(
          'error',
          `${missed} of ${earlier.length} earlier runs could not be shown ` +
            '(not archived yet, incomplete or missing in the archive, or rate limited).'
        );
      } else {
        showStatus('');
      }
      render(base, true);
    } catch (err) {
      if (request === trendRequest) {
        showStatus('error', 'Earlier runs could not be loaded.');
      }
    }
  }

  function updateTrendUrl(count) {
    const url = new URL(window.location.href);
    if (count) {
      url.searchParams.set('trend', String(count));
    } else {
      url.searchParams.delete('trend');
    }
    window.history.replaceState(null, '', url);
  }

  // ---- rendering -----------------------------------------------------------

  function render(data, keepRange) {
    const timeZone = data.timezone || 'UTC';
    const x = localTimes(data.times, timeZone);
    const panels = buildPanels(data.surface || {});
    addTrend(panels, x, timeZone);
    const section = crossSection(data, x);
    if (section) {
      panels.unshift(section);
    }
    if (!panels.length) {
      throw new Error('This run has no surface data to draw at this place.');
    }

    runLabel.textContent = `${data.model} run ${fullRunLabel(data.run, timeZone)}`;
    const lastHour = data.hours[data.hours.length - 1];
    const where = [
      `grid point ${Number(data.latitude).toFixed(2)}, ${Number(data.longitude).toFixed(
        2
      )}`,
    ];
    if (data.elevation_ft !== null && data.elevation_ft !== undefined) {
      where.push(`${data.elevation_ft} ft`);
    }
    details.textContent = [
      data.source === 'forecast' ? 'Newest run' : 'Archived run',
      `${lastHour} hours`,
      where.join(', '),
      `times in ${zoneName(timeZone, data.run)}`,
    ].join(' · ');

    const missing = (data.missing || [])
      .filter((field) => FIELD_NAMES[field])
      .map((field) => FIELD_NAMES[field]);
    if (!section) {
      missing.push('upper-air levels');
    }
    missingNote.textContent = missing.length
      ? `Not provided by ${data.model} for this run: ${missing.join(', ')}.`
      : '';

    const range =
      keepRange && chart.layout && chart.layout.xaxis && chart.layout.xaxis.range;
    current = { x, hours: data.hours };
    const figure = buildFigure(panels, x);
    result.classList.remove('d-none');
    window.Plotly.react(chart, figure.traces, figure.layout, {
      responsive: true,
      // On a phone the toolbar covers the first legend, and pinch zoom does its job.
      displayModeBar: !isNarrow(),
      displaylogo: false,
      modeBarButtonsToRemove: ['select2d', 'lasso2d', 'autoScale2d'],
    });
    if (range) {
      window.Plotly.relayout(chart, { 'xaxis.range': range });
    } else {
      setRange(DEFAULT_RANGE_HOURS);
    }
  }

  // ---- data loading --------------------------------------------------------

  let runsRequest = 0;

  async function loadRuns(model, selected) {
    // A quick model change starts a new request; replies to older ones are ignored.
    const request = ++runsRequest;
    runSelect.replaceChildren(new Option('Latest', ''));
    runsNote.textContent = '';
    try {
      const response = await fetch(
        `${root.dataset.runsUrl}?model=${encodeURIComponent(model)}`
      );
      const body = await response.json();
      if (request !== runsRequest) {
        return;
      }
      if (!response.ok || body.status !== 'success') {
        throw new Error(body.error || 'unavailable');
      }
      body.runs.forEach((run) => {
        if (run.latest) {
          runSelect.options[0].textContent = `Latest: ${shortRunLabel(run.run)}`;
        } else {
          runSelect.add(new Option(shortRunLabel(run.run), run.run));
        }
      });
      runsNote.textContent =
        `${model} runs are kept every ${body.cycle_hours} hours from 00Z, back to ` +
        `${body.archive_start}. The newest few may not be archived yet.`;
    } catch (err) {
      if (request !== runsRequest) {
        return;
      }
      runsNote.textContent =
        'Recent runs could not be listed; you can still type a run.';
    }
    if (selected) {
      const match = [...runSelect.options].find((option) => option.value === selected);
      if (match) {
        runSelect.value = selected;
      } else {
        runText.value = selected;
      }
    }
  }

  function updateUrl(model, run) {
    const url = new URL(window.location.href);
    url.searchParams.set('model', model);
    url.searchParams.set('run', run);
    window.history.replaceState(null, '', url);
  }

  function rememberPlace() {
    try {
      const name = root.dataset.placeName;
      window.localStorage.setItem(
        'weather:lastPlace',
        JSON.stringify({
          name,
          path: `${root.dataset.placePath}?name=${encodeURIComponent(name)}`,
        })
      );
    } catch (err) {
      // Storage can be blocked (private windows); the page works without it.
    }
  }

  async function loadMeteogram() {
    if (!window.Plotly) {
      showStatus(
        'error',
        'The charting library did not load. Check your connection and reload.'
      );
      return;
    }
    const model = modelSelect.value;
    const run = runText.value.trim() || runSelect.value;
    const params = new URLSearchParams({
      latitude: root.dataset.latitude,
      longitude: root.dataset.longitude,
      model,
    });
    if (run) {
      params.set('run', run);
    }
    submit.disabled = true;
    trendRequest += 1; // an earlier-runs load still in flight must not touch this one
    showStatus(
      'loading',
      `Loading the ${model} ${
        run ? run : 'latest'
      } run. A full run can take a few seconds.`
    );
    try {
      // The browser fetches the run from Open-Meteo itself (see model_data.js).
      const answer = await window.ModelData.loadMeteogram(
        Object.fromEntries(params),
        root.dataset.requestUrl
      );
      const body = answer.body || {};
      if (answer.status === 429) {
        throw new Error('Too many requests. Wait a minute and try again.');
      }
      if (answer.status !== 200 || body.status !== 'success') {
        let message =
          body.error || `The run could not be loaded (HTTP ${answer.status}).`;
        if (/does not cover/.test(message)) {
          message +=
            '. RRFS-NA covers North America; GFS, ICON, ECMWF and AIFS cover everywhere.';
        }
        throw new Error(message);
      }
      showStatus('');
      currentData = body;
      trendRuns = [];
      trendSelect.value = '0';
      render(body);
      updateUrl(model, body.run);
      updateTrendUrl(0);
      rememberPlace();
      return true;
    } catch (err) {
      result.classList.add('d-none');
      // Forget the hidden run so the earlier-runs control cannot bring it back.
      currentData = null;
      trendRuns = [];
      trendSelect.value = '0';
      showStatus('error', err.message);
      return false;
    } finally {
      submit.disabled = false;
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    loadMeteogram();
  });
  modelSelect.addEventListener('change', () => {
    runText.value = '';
    loadRuns(modelSelect.value);
  });
  runSelect.addEventListener('change', () => {
    runText.value = '';
  });
  trendSelect.addEventListener('change', () => loadTrend(Number(trendSelect.value)));
  document.querySelectorAll('[data-range-hours]').forEach((button) => {
    button.addEventListener('click', () => setRange(Number(button.dataset.rangeHours)));
  });

  // A shared link can ask for earlier runs too (&trend=2 or 4).
  const initialTrend = new URLSearchParams(window.location.search).get('trend');
  loadRuns(modelSelect.value, root.dataset.initialRun).then(async () => {
    if (
      root.dataset.autoload &&
      (await loadMeteogram()) &&
      ['2', '4'].includes(initialTrend)
    ) {
      trendSelect.value = initialTrend;
      loadTrend(Number(initialTrend));
    }
  });
})();
