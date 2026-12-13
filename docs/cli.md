# CLI & Data Collection

All functionality is provided by the `fbmon` CLI (or `poetry run python -m fritzboxmonitoring`). Logs are written to `STDERR`.

## Subcommands

- `fbmon myip` – external provider IP
- `fbmon tr064 [--with-devicelog]` – TR-064 information
- `fbmon webapi-dump [URL] [--output DIR] [--no-mask] [--disable-api] [--disable-generic] [--disable-data] [--disable-tr064] [--always-write]` – web interface + TR-064 dump into one ZIP
- `fbmon run [--force]` – collect all data and refresh the analysis cache (see below)
- `fbmon web [--address ADDR] [--port PORT] [--headless/--no-headless] [--demo] [--demo-seed N]` – start the Streamlit web app (see below)

### Global Options

- `--debug` / `-d` (or `DEBUG=1`) – verbose logging
- `--env-file PATH` – environment file to load (default: `.env` in current directory or project root)
- `--version` – print version and exit

## Data Collection (`fbmon run`)

`fbmon run` collects data and refreshes the web app's analysis cache (no rendering).
It loads `.env` without overriding existing environment variables, then runs these isolated steps (a failing step is logged and the rest continues; exit code `1` if any step failed):

1. `fbmon webapi-dump` → `$FB_PAGESROOTDIR/*_fritzbox-data.zip` (Web-API incl. `dino_eventlog.json` + compact `tr064.json`; falls back to a TR-064-only ZIP with `NewDeviceLog` and exit code `1` if the Web-API fails)
2. Optional `chown` of `$OUTPUT_DIR` entries to `$OUTPUT_OWNER` (only entries with a different owner)
3. Analysis cache: new dumps are extracted in parallel into `$TEMP/fbmon-cache` (RAM disk, ~150 MB; cold ~30 s, afterwards only new dumps), so the web app never has to start a process pool

An existing `$OUTPUT_DIR/fritzbox_logs.gz` is still read as a read-only legacy archive and merged with the ZIP event logs.

### Freshness & Staleness Alert

- Acquisition steps are skipped while their target is younger than `MAX_AGE_MINUTES`. Use `--force` to ignore freshness.
- After acquisition, the newest `$FB_PAGESROOTDIR/*_fritzbox-data.zip` must be younger than `STALE_ALERT_HOURS` (default `24`, `0` = disabled). Otherwise an error is written to `STDERR` (cron mails it when `STDOUT` is discarded), the label `<name>_stale` is recorded, and the exit code is `1`. This catches steps that fail silently over a long time (e.g., a changed TLS certificate). Unchanged web dumps are intentionally not rewritten, so a dump is judged by its newest ZIP in the directory.

### Configuration

See [`env.template`](../env.template) for all settings (`FB_*`, `OUTPUT_DIR`, `TEMP`, `MAX_AGE_MINUTES`, `WEBAPI_MAX_AGE_MINUTES`, `STALE_ALERT_HOURS`, `OUTPUT_OWNER`). Outputs may contain secrets and are created with umask `077`.

For TLS setup, see [Deployment](deployment.md#1-install--configure-host).

## Web App (`fbmon web`)

`fbmon web` starts the Streamlit web app (`fritzboxmonitoring/webapp/app.py`), which reads the data collected by `fbmon run`.

- `poetry run fbmon web` – serves on `localhost:8501`
- `poetry run fbmon web --demo [--demo-seed 42]` – starts in demo mode with simulated data (including outages), no real FRITZ!Box dumps required (seed defaults to `42`; can also be set via `FBMON_DEMO=1` / `FBMON_DEMO_SEED` or toggled in the sidebar)
- `--address ADDR` (default `localhost`), `--port PORT` (default `8501`)
- `--headless/--no-headless` (default headless: no browser is opened)

The `--env-file` (default `.env`) is loaded before the app starts, so the app sees `FB_PAGESROOTDIR` and the other settings. The app cache lives in `$TEMP/fbmon-cache` (use the same `TEMP` for cron and the web service). New dumps and log lines are picked up automatically on the next page view; the sidebar button **Daten neu laden** forces a reload.

### Pages

Übersicht, DSL, Ausfälle & SLA, WLAN, System & Energie, Geräte, Traffic, Smarthome & DECT, Telefonie, Ereignislog, Datenqualität (see [Screenshots](screenshots.md)).
