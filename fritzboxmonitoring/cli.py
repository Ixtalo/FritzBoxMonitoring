"""Command line interface (``fbmon``)."""

from importlib.metadata import version as _pkg_version
import os
from pathlib import Path
import subprocess
import sys
from typing import Annotated

from dotenv import load_dotenv
from loguru import logger
from pydantic import ValidationError
import typer

from fritzboxmonitoring.collect import myip, pipeline
from fritzboxmonitoring.collect import tr064 as tr064_info
from fritzboxmonitoring.collect import webapi as webapi_dump
from fritzboxmonitoring.core import logging as logging_setup
from fritzboxmonitoring.core.settings import Settings, load_settings, resolve_env_file


app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="FritzBox monitoring tools.",
    context_settings={"help_option_names": ["-h", "--help"]},
)

# field name -> environment variable name (for error messages)
_ENV_NAMES = {"address": "FB_ADDRESS", "user": "FB_USER", "password": "FB_PASS"}


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"fbmon {_pkg_version('fritzboxmonitoring')}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    debug: Annotated[bool, typer.Option("--debug", "-d", envvar="DEBUG", help="Enable debug logging.")] = False,
    env_file: Annotated[
        Path | None,
        typer.Option("--env-file", help="Environment (config) file (default: .env in cwd or project root)."),
    ] = None,
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version and exit.")
    ] = False,
) -> None:
    """FritzBox monitoring tools."""
    del version  # handled by the eager callback
    logging_setup.setup_logging(debug)
    ctx.obj = resolve_env_file(env_file)


def _settings(ctx: typer.Context) -> Settings:
    """Load the settings lazily; exit with code 2 and a clear message if required ones are missing."""
    try:
        settings = load_settings(ctx.obj)
    except ValidationError as ex:
        missing = []
        for err in ex.errors():
            if err["type"] == "missing":
                field = str(err["loc"][0])
                missing.append(_ENV_NAMES.get(field, field))
        typer.echo(
            f"Missing or invalid settings: {', '.join(missing) or ex}. Set them in the environment or an env file.",
            err=True,
        )
        raise typer.Exit(2) from ex
    logger.info("fbmon {}", _pkg_version("fritzboxmonitoring"))
    return settings


@app.command("myip")
def myip_cmd(ctx: typer.Context) -> None:
    """Print the external IP address and related data as JSON."""
    raise typer.Exit(myip.run(_settings(ctx)))


@app.command("tr064")
def tr064_cmd(
    ctx: typer.Context,
    with_devicelog: Annotated[bool, typer.Option("--with-devicelog", help="Include the DeviceLog.")] = False,
) -> None:
    """Print FritzBox information via TR-064."""
    raise typer.Exit(tr064_info.run(_settings(ctx), with_devicelog=with_devicelog))


@app.command("webapi-dump")
def webapi_dump_cmd(
    ctx: typer.Context,
    url: Annotated[str | None, typer.Argument(help="FritzBox URL or address (default: FB_WEBAPI_URL).")] = None,
    output: Annotated[
        Path | None, typer.Option("--output", help="Output directory (default: FB_PAGESROOTDIR, i.e. output/7590).")
    ] = None,
    no_mask: Annotated[bool, typer.Option("--no-mask", help="Do not mask secrets in the dumps.")] = False,
    disable_api: Annotated[bool, typer.Option("--disable-api", help="Disable calls to /api/v0/*.")] = False,
    disable_generic: Annotated[bool, typer.Option("--disable-generic", help="Disable /api/v0/generic.")] = False,
    disable_data: Annotated[bool, typer.Option("--disable-data", help="Disable /data.lua calls.")] = False,
    disable_tr064: Annotated[
        bool, typer.Option("--disable-tr064", help="Do not embed TR-064 data (tr064.json).")
    ] = False,
    always_write: Annotated[bool, typer.Option("--always-write", help="Write even if unchanged.")] = False,
) -> None:
    """Dump FritzBox Web-API (and TR-064) data into a ZIP file."""
    settings = _settings(ctx)
    fb_url = url or settings.webapi_url
    if not fb_url.startswith("http"):
        fb_url = f"https://{fb_url}"
    cert = webapi_dump.check_tls_cert(webapi_dump.resolve_tls_cert(settings.tls_cert))
    code = webapi_dump.run(
        fb_url,
        settings.user,
        settings.password.get_secret_value(),
        output or settings.pagesrootdir,
        disable_api=disable_api,
        disable_generic=disable_generic,
        disable_data=disable_data,
        mask=not no_mask,
        session=webapi_dump.create_session(cert),
        always_write=always_write,
        timeout=settings.timeout,
        tr064_settings=None if disable_tr064 else settings,
    )
    raise typer.Exit(code)


@app.command("run")
def run_cmd(
    ctx: typer.Context,
    force: Annotated[bool, typer.Option("--force", help="Ignore freshness checks, run every step.")] = False,
) -> None:
    """Collect FritzBox data."""
    raise typer.Exit(pipeline.run_pipeline(_settings(ctx), force=force, env_file=ctx.obj))


@app.command("web")
def web_cmd(
    ctx: typer.Context,
    address: Annotated[str, typer.Option("--address", help="Address to bind the web server to.")] = "localhost",
    port: Annotated[int, typer.Option("--port", help="Port of the web server.")] = 8501,
    headless: Annotated[
        bool, typer.Option("--headless/--no-headless", help="Do not open a browser (default: headless).")
    ] = True,
    demo: Annotated[bool, typer.Option("--demo", help="Start with simulated demo data (including outages).")] = False,
    demo_seed: Annotated[int, typer.Option("--demo-seed", min=0, help="Random seed for demo mode (default: 42).")] = 42,
) -> None:
    """Start the Streamlit web app."""
    env_file: Path | None = ctx.obj
    if env_file is not None:
        load_dotenv(env_file, override=False)
    app_path = Path(__file__).parent / "webapp" / "app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app_path),
        "--server.address",
        address,
        "--server.port",
        str(port),
        "--server.headless",
        "true" if headless else "false",
        "--browser.gatherUsageStats",
        "false",
    ]
    if demo or demo_seed != 42:
        env = {**os.environ, "FBMON_DEMO_SEED": str(demo_seed)}
        if demo:
            env["FBMON_DEMO"] = "1"
        result = subprocess.run(cmd, env=env, check=False)
    else:
        result = subprocess.run(cmd, check=False)
    raise typer.Exit(result.returncode)
