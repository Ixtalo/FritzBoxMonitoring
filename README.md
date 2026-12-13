# FritzBox Monitoring

Long-term monitoring for your FRITZ!Box: collect Web-API and TR-064 snapshots with the `fbmon` CLI and analyze DSL quality, outages & SLA, Wi-Fi, traffic, system & energy, devices, Smart Home/DECT, telephony, and event logs in an interactive Streamlit web app.

## Quick Start

Requires Python 3.11+ and [Poetry](https://python-poetry.org/docs/#installation).

```bash
poetry sync --only=main
cp env.template .env   # set FritzBox address and credentials
poetry run fbmon run   # collect data
poetry run fbmon web   # start web app on http://localhost:8501
```

Try the web app without a FRITZ!Box using simulated data:

```bash
poetry run fbmon web --demo
```

Run `poetry run fbmon --help` for all commands and options.

## Screenshots

<!-- screenshots:start -->

Generated in demo mode by `tools/screenshots.py`.

#### Overview

![Overview](docs/images/screenshot_overview.jpg)

#### DSL

![DSL](docs/images/screenshot_dsl.jpg)

#### Outages & SLA

![Outages & SLA](docs/images/screenshot_outages.jpg)

All screenshots with short explanations: [docs/screenshots.md](docs/screenshots.md)

<!-- screenshots:end -->

## Documentation

- [CLI & Data Collection](docs/cli.md) - `fbmon` commands, `fbmon run` pipeline, caching, configuration and web app options
- [Deployment](docs/deployment.md) - Quick setup with cronjob, Podman Quadlet and optional Nginx reverse proxy
- [Screenshots](docs/screenshots.md) - All web app pages and tabs with explanations
- [Development](docs/development.md) - Endpoint discovery and screenshots script
