// Weather App JavaScript, loaded on every page.
document.addEventListener('DOMContentLoaded', function () {
  // Initialize tooltips
  const tooltipTriggerList = [].slice.call(
    document.querySelectorAll('[data-bs-toggle="tooltip"]')
  );
  tooltipTriggerList.forEach(function (el) {
    new bootstrap.Tooltip(el);
  });

  // Initialize modals
  const modalList = [].slice.call(document.querySelectorAll('.modal'));
  modalList.forEach(function (modal) {
    new bootstrap.Modal(modal);
  });
});

// Centralized weather icon logic
function getWeatherIcon(conditions, isDaytime = true, pop = null) {
  const c = conditions.toLowerCase();
  const isStorm = c.includes('storm') || c.includes('thunder') || c.includes('t-storm');
  const isSnow = c.includes('snow') || c.includes('flurries') || c.includes('blizzard');
  const isIce =
    c.includes('ice') ||
    c.includes('icy') ||
    c.includes('freezing') ||
    c.includes('sleet');
  const isRain =
    (c.includes('rain') || c.includes('shower') || c.includes('drizzle')) &&
    !isSnow &&
    !isIce;
  const isMixed = isRain && isSnow;

  // If we have precipitation probability, adjust icon based on it
  if (pop !== null && pop !== undefined) {
    const popVal = parseInt(pop);

    if (popVal >= 45) {
      // High chance: show precipitation type
      if (isStorm) {
        return 'bolt';
      }
      if (isMixed) {
        return 'cloud-meatball';
      }
      if (isSnow) {
        return 'snowflake';
      }
      if (isIce) {
        return 'cloud-meatball';
      }
      if (isRain) {
        return 'tint';
      }
    } else if (popVal >= 15) {
      // Medium chance: show cloud + precipitation
      if (isStorm) {
        return 'cloud-bolt';
      }
      if (isMixed) {
        return 'cloud-meatball';
      }
      if (isSnow) {
        return 'cloud-snow';
      }
      if (isIce) {
        return 'cloud-meatball';
      }
      if (isRain) {
        return 'cloud-rain';
      }
    } else {
      // Low chance: show just sky type
      if (c.includes('partly')) {
        return isDaytime ? 'cloud-sun' : 'cloud-moon';
      }
      if (c.includes('sunny') || c.includes('clear')) {
        return isDaytime ? 'sun' : 'moon';
      }
      if (c.includes('cloud') || c.includes('overcast')) {
        return 'cloud';
      }
    }
  }

  // Default behavior (no PoP or couldn't parse it)
  if (isStorm) {
    return 'bolt';
  }
  if (isIce) {
    return 'cloud-meatball';
  }
  if (isSnow) {
    return 'snowflake';
  }
  if (c.includes('fog') || c.includes('mist') || c.includes('haze')) {
    return 'smog';
  }
  if (isRain) {
    return 'cloud-rain';
  }
  if (c.includes('wind') && !c.includes('cloudy')) {
    return 'wind';
  }
  if (c.includes('partly')) {
    return isDaytime ? 'cloud-sun' : 'cloud-moon';
  }
  if (c.includes('sunny') || c.includes('clear') || c.includes('fair')) {
    return isDaytime ? 'sun' : 'moon';
  }
  if (c.includes('cloud') || c.includes('overcast')) {
    return 'cloud';
  }
  return isDaytime ? 'cloud-sun' : 'cloud-moon';
}

// CSRF Token handling
function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) {
    return parts.pop().split(';').shift();
  }
  return '';
}

function getCsrfToken() {
  return (
    document.querySelector('[name=csrfmiddlewaretoken]')?.value ||
    document.querySelector('input[name="csrfmiddlewaretoken"]')?.value ||
    document.querySelector('meta[name=csrf-token]')?.getAttribute('content') ||
    getCookie('csrftoken') ||
    ''
  );
}

// API Request helper
async function apiRequest(url, options = {}) {
  const defaultOptions = {
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': getCsrfToken(),
      ...options.headers,
    },
  };

  const response = await fetch(url, { ...defaultOptions, ...options });

  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`);
  }

  return response.json();
}

// Calculate apparent temperature (feels like) in JS
function calculateApparentTemperature(tempF, humidityPct, windSpeedMph) {
  if (tempF === null || tempF === undefined) {
    return null;
  }
  // Heat Index for hot conditions (≥80°F)
  if (tempF >= 80 && humidityPct !== null && humidityPct !== undefined) {
    const rh = humidityPct;
    // Rothfusz regression heat index formula
    let hi = -42.379 + 2.04901523 * tempF + 10.14333127 * rh;
    hi += -0.22475541 * tempF * rh + -0.00683783 * tempF * tempF;
    hi += -0.05481717 * rh * rh + 0.00122874 * tempF * tempF * rh;
    hi += 0.00085282 * tempF * rh * rh + -0.00000199 * tempF * tempF * rh * rh;
    return Math.round(hi);
  }
  // Wind Chill for cold conditions (≤50°F with wind ≥3mph)
  if (
    tempF <= 50 &&
    windSpeedMph !== null &&
    windSpeedMph !== undefined &&
    windSpeedMph >= 3
  ) {
    let wc = 35.74 + 0.6215 * tempF - 35.75 * Math.pow(windSpeedMph, 0.16);
    wc += 0.4275 * tempF * Math.pow(windSpeedMph, 0.16);
    return Math.round(wc);
  }
  // Moderate conditions - apparent temperature equals actual temperature
  return Math.round(tempF);
}

// Page scripts (location_detail.html) call these as globals.
window.getWeatherIcon = getWeatherIcon;
window.apiRequest = apiRequest;
window.calculateApparentTemperature = calculateApparentTemperature;
