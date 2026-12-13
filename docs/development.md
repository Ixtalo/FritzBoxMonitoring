# Development

## Find FRITZ!Box Endpoint URIs

1. Open the browser developer console (e.g., Firefox `F12`)
2. Log in to the FRITZ!Box and click through all pages
3. Save the network log as HAR
4. Format and extract URLs:

```bash
json_pp < fritzbox.har > fritzbox.har.json
egrep '"url" *:' fritzbox.har.json | sort -u
```

## Generating Screenshots

`tools/screenshots.py` captures all web app pages and tabs in demo mode and updates `docs/screenshots.md` and `README.md`:

```bash
poetry sync --with screenshots
poetry run playwright install chromium
poetry run python tools/screenshots.py
```
