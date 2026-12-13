"""Create screenshots of the Streamlit web app (demo mode) and embed them in the README.

Usage: ``poetry run python tools/screenshots.py [--pages dsl --pages wlan] [--url http://localhost:8501]``
Requires the optional ``screenshots`` dependency group (playwright + chromium).
"""

import ast
from collections.abc import Iterator
import contextlib
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

from loguru import logger
import typer


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fritzboxmonitoring.core.logging import setup_logging  # noqa: E402


# Without these Chromium never produces frames in this container (requestAnimationFrame never fires, screenshots hang).
BROWSER_ARGS = ["--disable-gpu", "--disable-software-rasterizer"]
APP_PATH = ROOT / "fritzboxmonitoring" / "webapp" / "app.py"
START_MARKER = "<!-- screenshots:start -->"
END_MARKER = "<!-- screenshots:end -->"
# Page registry in display order: slug (file names, --pages) -> (English nav title, app url_path).
PAGES: dict[str, tuple[str, str]] = {
    "overview": ("Overview", "uebersicht"),
    "dsl": ("DSL", "dsl"),
    "outages": ("Outages & SLA", "ausfaelle"),
    "wlan": ("Wi-Fi", "wlan"),
    "system": ("System & Energy", "system"),
    "devices": ("Devices", "geraete"),
    "traffic": ("Traffic", "traffic"),
    "smarthome": ("Smart Home & DECT", "smarthome"),
    "telephony": ("Telephony", "telefonie"),
    "eventlog": ("Event Log", "ereignisse"),
    "quality": ("Data Quality", "datenqualitaet"),
}

DEFAULT_HIGHLIGHTS = ("overview", "dsl", "outages")

# Explanations for the gallery, keyed by page slug and by (page slug, tab slug); see webapp/views for the sources.
DESCRIPTIONS: dict[str | tuple[str, str], str] = {
    "overview": (
        "Current key figures of the FRITZ!Box with deltas against the state 30 days ago and the availability of the "
        "selected period, followed by sparklines of sync rate, SNR margin, CPU temperature and active devices "
        "and a table of the latest warnings and errors."
    ),
    "dsl": (
        "Quality of the DSL line from the FRITZ!Box snapshots. Dashed lines show the technical limit (DSLAM) and "
        "the line capacity; a rate that stays below them means the line was throttled."
    ),
    ("dsl", "sync_rate"): "Down- and upstream sync rate over time, its distribution and key figures.",
    ("dsl", "signal_quality"): "SNR margin (higher is more stable) and line attenuation (lower is better).",
    ("dsl", "errors"): "DSL error counters (ES, SES, CRC, uncorrected DTUs) per interval, optionally log-scaled.",
    (
        "dsl",
        "details_and_spectrum",
    ): "Hourly values of the last 7 days from the newest snapshot and the current DSL spectrum.",
    "outages": (
        "Outages derived from the device log: an outage starts when the DSL sync is lost and ends when the "
        "internet connection is back. Shows count, total, median and longest outage."
    ),
    ("outages", "calendar"): "Calendar heatmap with one cell per day; the darker the red, the more outages.",
    ("outages", "pattern_and_duration"): "Outages by weekday and hour, and the distribution of their durations.",
    ("outages", "timeline"): "Outage minutes per week or month and the data rates negotiated after each resync.",
    (
        "outages",
        "availability_sla",
    ): "Availability per year and month against the SLA target, plus the 10 longest outages.",
    ("outages", "causes"): "Connection-relevant device log events per month and category.",
    "wlan": (
        "Airtime is the share of time the radio channel is busy (own and foreign networks); permanently high values "
        "point to congestion or interference. Band and threshold are selectable."
    ),
    ("wlan", "airtime"): "Airtime over time for the selected band with threshold, as heatmap and as boxplot.",
    ("wlan", "channels"): "Radio channel used by the FRITZ!Box per band over time and how often each channel was used.",
    (
        "wlan",
        "neighbors",
    ): "Foreign WLAN networks in range over time and per channel; many on one channel mean more interference.",
    "system": (
        "Load and temperature of the FRITZ!Box. The band shows minimum to maximum per day, the line the daily mean."
    ),
    ("system", "cpu"): "CPU usage per day and its distribution.",
    ("system", "temperature"): "CPU temperature per day, a date-by-time-of-day heatmap and its distribution.",
    ("system", "ram"): "RAM usage per day and its distribution.",
    ("system", "energy"): "Share of each component in the energy consumption of the FRITZ!Box (daily mean, stacked).",
    "devices": (
        "Number of devices connected to the FRITZ!Box (active, online, WLAN, LAN), new and vanished devices per "
        "month or week, and a searchable table of the devices in the newest snapshot."
    ),
    "traffic": (
        "Data volume of the internet access (downstream received, upstream sent) in GiB, reconstructed from the "
        "FRITZ!Box counters."
    ),
    ("traffic", "month"): "Monthly traffic as bars with a table.",
    ("traffic", "day"): "Daily traffic for the selected period.",
    ("traffic", "year"): "Yearly totals as chart and table.",
    "smarthome": (
        "Temperatures, battery levels and connection state of the FRITZ!DECT devices as well as radio channel "
        "and interference of the DECT base."
    ),
    (
        "smarthome",
        "smart_home",
    ): "Device temperatures, battery levels against an adjustable threshold and a table of the latest state.",
    ("smarthome", "dect"): "DECT channel, interference and handsets over time.",
    "telephony": "Evaluation of the call list. Only counts and durations are shown, no phone numbers or names.",
    "eventlog": (
        "Device log events of the FRITZ!Box, categorized automatically and filterable, plus the history of "
        "changes of the external IP address. The period follows the log, not the sidebar."
    ),
    "quality": (
        "Checks whether the snapshots are gap-free and whether the FRITZ!Box queries succeeded: gaps between "
        "snapshots longer than one day and the program versions involved."
    ),
}


app = typer.Typer(add_completion=False, help=__doc__)


@dataclass
class PageResult:
    """Screenshot files of one page."""

    title: str
    slug: str
    file: str
    tabs: list[tuple[str, str]] = field(default_factory=list)


def slugify(label: str) -> str:
    """Convert a label into a file-name-safe slug.

    :param label: Human-readable English label (may contain ``&``).
    :return: Lowercase ASCII slug with underscores.
    """
    text = label.replace("&", " and ").lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def screenshot_name(page: str, tab: str | None = None) -> str:
    """Build the screenshot file name.

    :param page: Page slug (key of :data:`PAGES`).
    :param tab: Optional English tab label.
    :return: File name such as ``screenshot_dsl_errors.jpg``.
    """
    suffix = f"_{slugify(tab)}" if tab else ""
    return f"screenshot_{page}{suffix}.jpg"


def load_page_spec(app_path: Path = APP_PATH) -> list[tuple[str, str]]:
    """Read ``(title, url_path)`` of every page from ``PAGE_SPEC`` without importing the app.

    Used to check :data:`PAGES` against the app; the titles are German there.

    :param app_path: Path of the Streamlit app module.
    :return: List of ``(title, url_path)`` in display order.
    """
    tree = ast.parse(app_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PAGE_SPEC" for t in node.targets):
            return [(ast.literal_eval(e.elts[1]), ast.literal_eval(e.elts[3])) for e in node.value.elts]
    raise ValueError(f"PAGE_SPEC not found in {app_path}")


def select_pages(slugs: list[str], only: list[str] | None) -> list[str]:
    """Filter pages by slug.

    :param slugs: All known page slugs in display order.
    :param only: Wanted slugs; empty or None selects all.
    :return: Selected slugs in display order.
    :raises ValueError: If a name is unknown.
    """
    if not only:
        return list(slugs)
    unknown = [name for name in only if name not in slugs]
    if unknown:
        raise ValueError(f"Unknown page(s): {', '.join(unknown)}; known: {', '.join(slugs)}")
    return [slug for slug in slugs if slug in only]


def describe(page: str, tab: str | None = None) -> str:
    """Look up the explanation of a page or tab.

    :param page: Page slug (key of :data:`PAGES`).
    :param tab: Optional English tab label.
    :return: Explanation, or an empty string if none is defined.
    """
    key = (page, slugify(tab)) if tab else page
    text = DESCRIPTIONS.get(key, "")
    if not text:
        logger.debug("No description for {}", key)
    return text


def rel_dir(md_file: Path, img_dir: Path) -> str:
    """Compute the image directory relative to the directory of a Markdown file.

    :param md_file: Markdown file that links the images.
    :param img_dir: Directory containing the images.
    :return: POSIX-style relative path.
    """
    return Path(os.path.relpath(img_dir, md_file.parent)).as_posix()


def render_readme_block(
    results: list[PageResult],
    highlights: list[str] | tuple[str, ...] = DEFAULT_HIGHLIGHTS,
    img_dir: str = "docs/images",
) -> str:
    """Render the Markdown block (including markers) for the README: highlight pages and a gallery link.

    :param results: Captured pages.
    :param highlights: Page slugs to show, in this order.
    :param img_dir: Image directory relative to the README.
    :return: Markdown text.
    """
    by_slug = {r.slug: r for r in results}
    lines = [START_MARKER, "", "Generated in demo mode by `tools/screenshots.py`.", ""]
    for slug in highlights:
        if slug in by_slug:
            res = by_slug[slug]
            lines += [f"#### {res.title}", "", f"![{res.title}]({img_dir}/{res.file})", ""]
    lines += ["All screenshots with short explanations: [docs/screenshots.md](docs/screenshots.md)", "", END_MARKER]
    return "\n".join(lines) + "\n"


def render_gallery(results: list[PageResult], seed: int, img_dir: str = "images") -> str:
    """Render the full gallery document (``docs/screenshots.md``).

    :param results: Captured pages.
    :param seed: Demo seed used for the capture.
    :param img_dir: Image directory relative to the gallery file.
    :return: Markdown text.
    """
    lines = [
        "# Screenshots",
        "",
        f"Generated in demo mode (seed {seed}) by `tools/screenshots.py`.",
        "",
    ]
    lines += [f"- [{r.title}](#{_anchor(r.title)})" for r in results]
    lines.append("")
    for res in results:
        lines += [f"## {res.title}", ""]
        if text := describe(res.slug):
            lines += [text, ""]
        lines += [f"![{res.title}]({img_dir}/{res.file})", ""]
        for label, file in res.tabs:
            lines += [f"### {label}", ""]
            if text := describe(res.slug, label):
                lines += [text, ""]
            lines += [f"![{label}]({img_dir}/{file})", ""]
    return "\n".join(lines)


def _anchor(title: str) -> str:
    """Build a GitHub-style heading anchor.

    :param title: Heading text.
    :return: Anchor without ``#``.
    """
    text = re.sub(r"[^\w\s-]", "", title.lower())
    return re.sub(r"\s", "-", text.strip())


def update_readme(text: str, block: str) -> str:
    """Replace the marked block or insert it after the ``Pages:`` paragraph.

    :param text: README content.
    :param block: Output of :func:`render_readme_block`.
    :return: Updated README content.
    :raises ValueError: If no markers and no ``Pages:`` paragraph exist.
    """
    block = block.rstrip("\n")
    pattern = re.compile(re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER), re.DOTALL)
    if pattern.search(text):
        return pattern.sub(lambda _: block, text, count=1)
    match = re.search(r"^Pages:.*?(?:\n\s*\n|\Z)", text, re.DOTALL | re.MULTILINE)
    if not match:
        raise ValueError("README has no markers and no 'Pages:' paragraph to insert after")
    head = text[: match.end()]
    if not head.endswith("\n\n"):
        head = head.rstrip("\n") + "\n\n"
    return f"{head}### Screenshots\n\n{block}\n\n{text[match.end() :]}"


def _wait_health(port: int, timeout: float) -> None:
    """Poll the Streamlit health endpoint until it answers.

    :param port: Server port.
    :param timeout: Seconds to wait at most.
    """
    url = f"http://localhost:{port}/_stcore/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.5)
    raise TimeoutError(f"Streamlit did not become healthy on port {port} within {timeout:.0f}s")


@contextlib.contextmanager
def streamlit_server(port: int, seed: int, timeout: float = 90.0) -> Iterator[str]:
    """Run the app in demo mode as a subprocess.

    :param port: Server port.
    :param seed: Demo seed.
    :param timeout: Startup timeout in seconds.
    :return: Base URL of the server.
    """
    env = {**os.environ, "FBMON_DEMO": "1", "FBMON_DEMO_SEED": str(seed)}
    cmd = [
        sys.executable, "-m", "streamlit", "run", str(APP_PATH),
        "--server.headless", "true", "--server.port", str(port), "--server.address", "localhost",
        "--browser.gatherUsageStats", "false",
    ]  # fmt: skip
    logger.info("Starting Streamlit on port {} (seed {})", port, seed)
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_health(port, timeout)
        yield f"http://localhost:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        logger.info("Streamlit stopped")


def ensure_browsers_path() -> None:
    """Point Playwright to ``~/.local/share/ms-playwright`` if unset and that directory exists."""
    browsers = Path.home() / ".local" / "share" / "ms-playwright"
    if browsers.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))


def _wait_ready(page, settle: float, timeout_ms: int = 60000) -> None:
    """Wait until Streamlit finished running, content is present and the visible charts are stable.

    :param page: Playwright page.
    :param settle: Extra seconds to wait at the end.
    :param timeout_ms: Timeout for the running indicators.
    """
    page.wait_for_timeout(500)
    page.wait_for_selector('[data-testid="stStatusWidget"]', state="detached", timeout=timeout_ms)
    page.wait_for_selector('[data-testid="stSkeleton"]', state="detached", timeout=timeout_ms)
    elements = '[data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]'
    plots = ".js-plotly-plot:visible"
    last, stable, deadline = None, 0, time.monotonic() + 30
    while stable < 3 and time.monotonic() < deadline:
        state = (page.locator(elements).count(), page.locator(plots).count())
        stable = stable + 1 if state == last and state[0] > 0 else 0
        last = state
        page.wait_for_timeout(400)
    page.wait_for_timeout(int(settle * 1000))


def _open_page(page, base_url: str, title: str, path: str, default_path: str, timeout_ms: int = 60000) -> None:
    """Navigate to a page via the sidebar link (deep links are unreliable on a fresh Streamlit process).

    :param page: Playwright page (already on the app root with the sidebar rendered).
    :param base_url: Base URL of the app.
    :param title: Page title as shown in the sidebar.
    :param path: Page url_path.
    :param default_path: url_path of the default page (served at ``/``).
    :param timeout_ms: Navigation timeout.
    """
    link = page.locator('[data-testid="stSidebarNavLink"]').filter(has_text=re.compile(re.escape(title)))
    link.first.click(timeout=timeout_ms)
    expect = "" if path == default_path else path
    page.wait_for_function(
        "e => location.pathname.replace(/\\/+$/, '').endsWith(e ? '/' + e : '')", arg=expect, timeout=timeout_ms
    )


def capture(
    base_url: str, slugs: list[str], out: Path, quality: int, size: tuple[int, int], settle: float
) -> list[PageResult]:
    """Take screenshots of all pages and their tabs.

    The browser uses English locale so that sidebar titles and tab labels match :data:`PAGES` and the file names.

    :param base_url: Base URL of the running app.
    :param slugs: Page slugs to capture (keys of :data:`PAGES`).
    :param out: Output directory.
    :param quality: JPEG quality.
    :param size: Viewport ``(width, height)``.
    :param settle: Extra settle time in seconds.
    :return: One result per page.
    """
    ensure_browsers_path()
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    default_path = next(iter(PAGES.values()))[1]
    last_title = list(PAGES.values())[-1][0]
    results: list[PageResult] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=BROWSER_ARGS)
        context = browser.new_context(viewport={"width": size[0], "height": size[1]}, locale="en-US")
        page = context.new_page()
        page.goto(f"{base_url}/")
        page.wait_for_selector('[data-testid="stSidebarNav"] >> text=' + last_title, timeout=60000)
        for slug in slugs:
            title, path = PAGES[slug]
            logger.info("Capturing page {}", slug)
            _open_page(page, base_url, title, path, default_path)
            _wait_ready(page, settle)
            if page.locator('[data-testid="stException"]').count():
                logger.warning("Page {} shows an exception", slug)
            file = screenshot_name(slug)
            page.screenshot(path=str(out / file), type="jpeg", quality=quality)
            res = PageResult(title, slug, file)
            tab_list = page.locator('[data-testid="stTabs"]').first.locator('[role="tab"]')
            labels = [tab_list.nth(i).inner_text().strip() for i in range(tab_list.count())]
            for i, label in enumerate(labels):
                tab_list.nth(i).click()
                _wait_ready(page, settle)
                tab_file = screenshot_name(slug, label)
                panel = page.locator('[data-testid="stTabs"]').first.locator('[role="tabpanel"]:visible').first
                panel.screenshot(path=str(out / tab_file), type="jpeg", quality=quality)
                res.tabs.append((label, tab_file))
                logger.debug("Tab {} -> {}", label, tab_file)
            results.append(res)
        browser.close()
    return results


@app.command()
def main(
    out: Path = typer.Option(ROOT / "docs" / "images", help="Output directory for the images."),
    gallery: bool = typer.Option(True, "--gallery/--no-gallery", help="Write the gallery Markdown file."),
    gallery_path: Path = typer.Option(ROOT / "docs" / "screenshots.md", help="Gallery Markdown file."),
    highlight: list[str] = typer.Option(
        list(DEFAULT_HIGHLIGHTS), "--highlight", help="Page slugs shown in the README."
    ),
    readme: bool = typer.Option(True, "--readme/--no-readme", help="Update README.md."),
    quality: int = typer.Option(85, help="JPEG quality."),
    port: int = typer.Option(8599, help="Port of the temporary Streamlit server."),
    seed: int = typer.Option(42, help="Demo seed."),
    pages: list[str] = typer.Option(None, "--pages", help="Only these page slugs (repeatable)."),
    url: str = typer.Option(None, help="Use a running instance instead of starting one."),
    width: int = typer.Option(1600, help="Viewport width."),
    height: int = typer.Option(1000, help="Viewport height."),
    settle: float = typer.Option(1.5, help="Extra seconds to wait before each screenshot."),
    debug: bool = typer.Option(False, "--debug", help="Debug logging."),
) -> None:
    """Capture screenshots of all web app pages and tabs."""
    setup_logging(debug)
    out = out if out.is_absolute() else ROOT / out
    try:
        selected = select_pages(list(PAGES), pages)
    except ValueError as exc:
        logger.error("{}", exc)
        raise typer.Exit(2) from exc
    out.mkdir(parents=True, exist_ok=True)
    if url:
        results = capture(url.rstrip("/"), selected, out, quality, (width, height), settle)
    else:
        with streamlit_server(port, seed) as base:
            results = capture(base, selected, out, quality, (width, height), settle)
    logger.info("Captured {} pages, {} tabs", len(results), sum(len(r.tabs) for r in results))
    if gallery:
        gallery_path = gallery_path if gallery_path.is_absolute() else ROOT / gallery_path
        gallery_path.parent.mkdir(parents=True, exist_ok=True)
        gallery_path.write_text(render_gallery(results, seed, rel_dir(gallery_path, out)), encoding="utf-8")
        logger.info("Wrote {}", gallery_path)
    if readme:
        path = ROOT / "README.md"
        block = render_readme_block(results, highlight, rel_dir(path, out))
        path.write_text(update_readme(path.read_text(encoding="utf-8"), block), encoding="utf-8")
        logger.info("Updated {}", path)


if __name__ == "__main__":
    app()
