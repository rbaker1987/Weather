# Ralph's Weather Django Application

A Django web application for weather forecasting using the National Weather Service API.

## Features

- **Web Interface**: Home page with "use my location" or place search; the place is carried in the URL (`/weather/<lat>,<lon>/`)
- **Model Comparison**: Compare forecasts from 10 weather models (GFS, ICON, ECMWF, AIFS, GEM, HRRR, RRFS, RRFS-NA, RGEM, NBM)
- **Temporary Locations**: View full forecasts for any map coordinates without saving
- **Animated Radar**: Interactive weather radar maps with play/pause controls and time scrubbing
- **REST API**: Geocoding, hourly forecasts, model comparison, and climate analysis endpoints
- **Real-time Data**: Current conditions, hourly/daily forecasts, and weather alerts from NWS
- **Timezone Support**: Accurate sunrise/sunset times with automatic timezone detection
- **Stateless**: No user accounts and no saved locations; nothing is stored per visitor
- **Component-based UI**: Reusable Django template components
- **Responsive Design**: Bootstrap 5 with temperature-based color coding

## Quick Start

```bash
# Install dependencies
pip install -e ".[django]"

# Setup database and run migrations
cd weather_app
python manage.py migrate

# Start development server
python manage.py runserver
```

Visit <http://localhost:8000> and use your location or search for a place.

## Development

### Code Quality Tools

**Python (Ruff):**

```bash
pip install -e ".[dev]"
ruff check .              # Lint
ruff check --fix .        # Auto-fix
ruff format .             # Format
```

**JavaScript (ESLint + Prettier):**

```bash
npm install
npm run lint:js           # Lint
npm run lint:js:fix       # Auto-fix
npm run format            # Format
```

**Pre-commit Hooks (Optional):**

```bash
pip install pre-commit
pre-commit install
```

### VS Code Setup

Install recommended extensions (`.vscode/extensions.json`) for auto-formatting on save.

**Running Django Development Server:**

The project includes a VS Code task for easy server startup:

1. Press **`Ctrl + Shift + P`** (Command Palette)
2. Type: **`Tasks: Run Task`**
3. Select: **`Django Runserver`**

The server will start at http://127.0.0.1:8000/

To stop the server, press **`Ctrl + C`** in the terminal.

**Historical Climate Analysis:**

The historical climate analysis compares a centered seven-day average around one
calendar day (month/day) across every completed year. It fetches daily weather
from the Open-Meteo archive and the
NOAA teleconnection indices automatically: daily CPC values for `nao`, `ao`, `pna`,
daily PSL values for `epo` and `wpo`, and monthly values for `oni` (ENSO), which is
only published monthly. Analysis averages each index over the same 7-day window as the
weather and reports Pearson r, Spearman, detrended r, r², p-value and 95% CI.
Nothing is stored: data is fetched on request and cached in memory. The
Historical Climate Analysis panel asks for only a month and day, then reports
annual weather samples and the strongest index relationship for each weather
value. It also identifies warm, cool, dry, and wet weeks as the top or bottom 10%
of the selected day's historical weekly distribution. These labels are
season-agnostic statistical departures, not claims of a heat wave, arctic outbreak,
drought, or flood.
NOAA's monthly feed is applied to every day of its month.

**UI Hint Plan:**

The historical analysis section now includes an inline explanation of its controls,
data sources, event thresholds, and correlation meaning. Extend this pattern across
the app in a later pass: inventory each workflow, add short contextual hints near
the relevant controls, link technical details to help text, and verify hints at
mobile and desktop widths without obscuring the primary actions.

## Usage

### Web Interface

- **Home**: Browser location weather with automatic geolocation
- **Models**: Compare forecasts from multiple weather prediction models
  - **Global Models**: GFS (16-day), ICON (7-day), ECMWF (10-day), AIFS (10-day), GEM (10-day)
  - **Regional Models**: HRRR (2-day), RRFS and RRFS-NA (84-hour; RRFS replaced NAM in Nov 2026), RGEM (2-day), NBM (11-day)
  - Interactive temperature and precipitation charts
  - Model-specific forecast day limits
- **Places**: Search by city, ZIP code, or coordinates, or use your browser location
- **Temporary Locations**: Click any map point to see full forecast data without saving
- **Forecasts**: 7-day forecasts with hourly breakdowns
- **Animated Radar**: Interactive weather radar with animation controls (play/pause, time slider)
- **Alerts**: Active NWS weather alerts for the chosen place
- **Timezone Support**: Accurate sunrise/sunset times with proper timezone handling

**Note:** Places are carried in the URL; nothing is saved in the session or database.

### REST API Examples

```bash
# Search for a place
curl "http://localhost:8000/api/geocode/?q=Austin,%20TX"

# Get hourly forecast
curl "http://localhost:8000/api/hourly_forecast/?lat=30.2672&lon=-97.7431&hours=24"

# Compare weather models (the server fetches the data)
curl "http://localhost:8000/api/model-comparison/?latitude=30.2672&longitude=-97.7431&models=GFS,ICON,ECMWF&forecast_days=7"

# What the models page asks Open-Meteo for: URLs, parameters and run times.
# The pages fetch model data from the visitor's browser, because Open-Meteo limits
# free use by address and the host's address is shared with other apps.
curl "http://localhost:8000/api/model-comparison/request/?latitude=30.2672&longitude=-97.7431&models=GFS,ICON&forecast_days=7"
curl "http://localhost:8000/api/meteogram/request/?latitude=30.2672&longitude=-97.7431&model=GFS"
```

### Management Commands

```bash
# Update all forecasts
python manage.py update_forecasts

# Update specific locations
python manage.py update_forecasts --locations uuid1 uuid2
```

## Architecture

### Data Flow

1. User shares their browser location or searches for a place (`/api/geocode/`)
2. The browser navigates to `/weather/<lat>,<lon>/?name=`
3. NWS API provides forecasts/alerts on demand
4. Apparent temperature calculated (heat index/wind chill)
5. Responses cached briefly; the SQLite database is a disposable cache

### Key Components

**Backend:**

- `weather/models.py` - Location, Forecast, Alert models
- `weather/views/` - Django page views: `pages.py` (home, regional reports), `place.py` (place page and panels), `models.py` (models page, meteogram); `weather/meteogram.py` - one model run at a place for the meteogram
- `weather/services.py` - NWS API integration
- `weather/utils/` - Geocoding, apparent temperature, datetime utilities
- `weather/api/hourly_forecast_api.py` - Hourly forecast API (NWS)
- `weather/api/model_comparison_api.py` - Multi-model forecast comparison via Open-Meteo

**Frontend:**

- `templates/weather/components/` - Reusable template fragments (location_selector.html, location_picker_map.html, radar_map.html, etc.)
- `static/weather/js/weather.js` - Dynamic UI interactions
- `static/weather/css/style.css` - Temperature-based styling

**Template Filters (`weather/templatetags/ui_tags.py`):**

- `condition_icon` - Maps forecast text to Font Awesome icons
- `temp_bg_class` - Returns temperature-based background class
- `should_show_feels_like` - Shows feels-like when ≥3°F difference

### Database

- **Development**: SQLite (`db.sqlite3`, excluded from git)
- **Production**: PostgreSQL/MySQL recommended
- **Persistence**: Disposable cache only; places are carried in the URL

## Configuration

Environment variables (optional):

```bash
DJANGO_SECRET_KEY=your-secret-key
DJANGO_DEBUG=False
DATABASE_URL=postgresql://user:pass@localhost/weather
```

## Render Deployment

Render setup expects commands in the repo root:

```bash
./render-build.sh
./render-start.sh
./render-worker.sh
./render-release.sh
```

Recommended Render settings:

- Root Directory: (leave blank)
- Build Command: `./render-build.sh`
- Start Command: `./render-start.sh`
- Worker Start Command: `./render-worker.sh`

Run migrations once after deploy:

```bash
./render-release.sh
```

### Render Postgres Connection (pgAdmin)

Use the External Database URL from Render when connecting locally:

1. Render dashboard -> Postgres service -> Connections.
2. Copy the External Database URL.
3. In pgAdmin, set:

- Host name/address: the host from the External URL
- Port: 5432
- Maintenance database: the database name
- Username: the user from Render
- Password: the Render password
- SSL Mode: require

If the connection fails, allow your IP in the Render database settings.

## Project Structure

```text
weather_app/
├── config/                  # Django settings
├── weather/                 # Main app
│   ├── api/                 # NWS API client
│   ├── utils/               # Helpers (geocoding, apparent temp)
│   ├── templatetags/        # Custom filters
│   ├── management/commands/ # CLI commands
│   └── migrations/          # Database migrations
├── templates/weather/       # HTML templates
│   └── components/          # Reusable fragments
└── static/weather/          # CSS/JS assets
tests/                       # Unit tests
```

## Recent Enhancements

### Multi-Model Weather Comparison (NEW)

- Compare forecasts from 10 weather prediction models on interactive charts
- Global models: GFS (NOAA), ICON (DWD), ECMWF, AIFS, GEM (ECCC)
- Regional high-resolution models: HRRR, RRFS, RRFS-NA, RGEM, NBM
- Model-specific forecast day limits (2-16 days) with dynamic UI
- Powered by Open-Meteo API for unified model access
- Model meteogram: one model run at a place, hour by hour, with an upper-air cross-section and earlier runs

### Temporary Location Support (NEW)

- Click anywhere on map to view full forecast without saving location
- Fetches real-time data from NWS API (grid points, observations, forecasts, alerts)
- Same rich UI as saved locations (current conditions, daily forecasts, alerts)
- Perfect for travel planning or checking weather at arbitrary coordinates

### Location Picker Map (NEW)

- Interactive Leaflet map modal for precise coordinate selection
- Defaults to current location with elevation display
- Coordinate rounding to 4 decimal places (~11m precision)
- Context-aware navigation (integrates with models and location pages)

### UI Refinements (NEW)

- Renamed "Dashboard" to "Home" throughout interface
- Changed Models icon from cloud to chart for clearer data visualization context
- Reorganized location detail header for more compact layout
- Removed decorative icons from model names for cleaner presentation
- Extracted reusable location selector component to eliminate code duplication
- Dynamic forecast days dropdown adapts to selected model capabilities

### Animated Radar Maps

- Interactive weather radar using Leaflet.js and NOAA/NWS WMS layers
- Animation controls: play/pause button and time slider
- 11 frames covering last 2 hours at 10-minute intervals
- Reusable `radar_map.html` component with configurable parameters
- Base map switching: Street view or satellite imagery
- Base reflectivity data with color-coded legend (NOAA/NWS MRMS)
- Automatic radar initialization on dashboard and location detail pages

### Timezone Support

- Accurate sunrise/sunset calculations using Astral library
- TimezoneFinder for automatic timezone detection by coordinates
- Per-date sun event tracking for multi-day forecasts
- Proper UTC handling with `datetime_utils` module
- Day/night icon selection based on local solar position

### Apparent Temperature

- Centralized calculation in `weather/utils/apparent_temperature.py`
- Heat Index (≥80°F) and Wind Chill (≤50°F, wind ≥3mph)
- Only displayed when difference ≥3°F
- New field: `Location.current_wind_gust` (requires migration)

### Component-Based Templates

- `location_selector.html` - Reusable location dropdown with map picker button
- `location_picker_map.html` - Interactive coordinate selection modal
- `radar_map.html` - Animated weather radar with Leaflet.js integration
- `forecast_period_card.html` - Day/night forecast display
- `section_header.html` - Standardized card headers
- Eliminated ~300 lines of duplicate markup across templates

## Contributing

Run tests before committing:

```bash
pytest tests/
ruff check .
npm run lint:js
```
