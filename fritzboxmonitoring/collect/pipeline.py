"""Data acquisition pipeline (``fbmon run``).

Every step is isolated: a failing step is logged and recorded, the remaining
steps still run. SSD writes are kept to a minimum: buffers go to ``TEMP``
(RAM disk), files are only touched when needed.
"""

from collections.abc import Callable, Iterable
import grp
import os
from pathlib import Path
import pwd
import subprocess
import sys
import time
from typing import Any

from dotenv import load_dotenv
from loguru import logger

from fritzboxmonitoring.analysis.storage.cache import default_cache_dir
from fritzboxmonitoring.core.settings import AnalysisConfig, Settings


_lstat = os.lstat


class Runner:
    """Run steps in isolation and record the failed ones."""

    def __init__(self) -> None:
        """Start with no failed steps."""
        self.failed: list[str] = []

    def step(self, label: str, fn: Callable[..., Any], *args: Any) -> bool:
        """Run ``fn(*args)``; a non-zero int result or an exception is a failure. Never raises."""
        t0 = time.monotonic()
        code: Any = 0
        try:
            code = fn(*args)
        except Exception as ex:
            logger.error("{} raised {}: {}", label, type(ex).__name__, ex)
            code = 1
        elapsed = int(time.monotonic() - t0)
        if isinstance(code, int) and not isinstance(code, bool) and code != 0:
            logger.error("{} FAILED (exit code {}) after {}s", label, code, elapsed)
            self.failed.append(label)
            return False
        logger.info("{} completed in {}s", label, elapsed)
        return True


def is_fresh(path: Path, max_age_minutes: float, force: bool) -> bool:
    """Return True when ``path`` exists and is younger than the limit (never with ``force``)."""
    if force:
        return False
    try:
        age = time.time() - Path(path).stat().st_mtime
    except OSError:
        return False
    return age < max_age_minutes * 60


def check_stale(runner: Runner, label: str, hours: float, paths: Iterable[Path]) -> None:
    """Record ``<label>_stale`` when the newest of ``paths`` is older than ``hours`` (or none exists). Read-only."""
    if hours <= 0:
        return
    paths = list(paths)
    newest: Path | None = None
    newest_mtime = 0.0
    for p in paths:
        if not p.is_file():
            continue
        m = p.stat().st_mtime
        if m > newest_mtime:
            newest, newest_mtime = p, m
    if newest is None:
        shown = " ".join(str(p) for p in paths)
        logger.error(
            "{} STALE: no data found ({}) - check the collection step (TLS certificate / credentials)", label, shown
        )
        runner.failed.append(f"{label}_stale")
        return
    age = time.time() - newest_mtime
    if age > hours * 3600:
        logger.error(
            "{} STALE: newest data '{}' is {}h old (> {}h) - check TLS certificate / credentials",
            label,
            newest,
            int(age // 3600),
            hours,
        )
        runner.failed.append(f"{label}_stale")


def _run_cmd(cmd: list[str], env: dict[str, str] | None = None) -> int:
    return subprocess.run(cmd, env=env, check=False).returncode


def acquire_aged(
    runner: Runner, label: str, max_age: float, target: Path, force: bool, fn: Callable[..., Any], *args: Any
) -> None:
    """Run the step unless ``target`` is younger than ``max_age`` minutes."""
    if is_fresh(target, max_age, force):
        logger.info("SKIP  {} - '{}' is fresh (< {} min)", label, target, max_age)
    else:
        logger.info("RUN   {} -> {}", label, target)
        runner.step(label, fn, *args)


def chown_needed(directory: Path, owner: str) -> int:
    """Chown the directory and all entries below it whose uid/gid differ from ``owner`` ("user[:group]").

    Returns the number of changed entries.
    """
    user, _, group = owner.partition(":")
    pw = pwd.getpwnam(user)
    uid = pw.pw_uid
    gid = grp.getgrnam(group).gr_gid if group else -1
    changed = 0

    def fix(path: str) -> None:
        nonlocal changed
        st = _lstat(path)
        if st.st_uid != uid or gid not in (-1, st.st_gid):
            os.chown(path, uid, gid, follow_symlinks=False)
            changed += 1

    fix(str(directory))
    for root, dirs, files in os.walk(directory):
        for name in (*dirs, *files):
            fix(os.path.join(root, name))
    return changed


def _chown_step(directory: Path, owner: str) -> None:
    """Run ``chown_needed`` as a pipeline step without treating its changed count as an exit code."""
    changed = chown_needed(directory, owner)
    logger.info("chown {}: updated {} {}", owner, changed, "entry" if changed == 1 else "entries")


def _py(*args: str, env_file: Path | None = None) -> list[str]:
    prefix = ["--env-file", str(env_file)] if env_file is not None else []
    return [sys.executable, "-m", "fritzboxmonitoring", *prefix, *args]


def warm_cache(pages: Path, logfile: Path, cache_dir: Path) -> int:
    """Extract new dumps into the web app's snapshot cache (``$TEMP/fbmon-cache``, RAM disk).

    Runs in the CLI process, where parallel extraction is safe; the long-running web app
    then only has to read the cache (it never starts a process pool itself).
    """
    from fritzboxmonitoring.analysis.dataset import Dataset  # noqa: PLC0415 (heavy, pandas)

    config = AnalysisConfig(
        pages_root_dir=pages,
        log_file=logfile if logfile.is_file() else None,
        output_dir=logfile.parent,
    )
    Dataset.load(config, cache_dir=cache_dir)
    return 0


def _acquire(runner: Runner, s: Settings, force: bool, env_file: Path | None = None) -> None:
    out = s.output_dir
    pages = s.pagesrootdir
    logger.info("--- Data Acquisition ---")
    dump = _py("webapi-dump", f"--output={pages}", env_file=env_file)
    if force:
        dump.append("--always-write")
    dump.append(s.webapi_url)
    acquire_aged(runner, "webapi_dump", s.webapi_max_age_minutes, pages, force, _run_cmd, dump)

    zips = sorted(pages.glob("*_fritzbox-data.zip")) or [pages / "*_fritzbox-data.zip"]
    check_stale(runner, "webapi_dump", s.stale_alert_hours, zips)

    if s.output_owner:
        logger.info("Setting ownership: chown {} (only entries with a different owner) in {}", s.output_owner, out)
        runner.step("chown", _chown_step, out, s.output_owner)
    else:
        logger.info("SKIP  chown - OUTPUT_OWNER not set")


def run_pipeline(
    settings: Settings,
    *,
    force: bool = False,
    env_file: Path | None = None,
) -> int:
    """Run the data acquisition; return 1 if any step failed, else 0."""
    t0 = time.monotonic()
    logger.info("=== fbmon run started on {} ===", os.uname().nodename)
    if env_file is not None:
        logger.info("Loading {}", env_file)
        load_dotenv(env_file, override=False)

    s = settings
    logfile = s.output_dir / "fritzbox_logs.gz"
    cache_dir = default_cache_dir()
    os.environ["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"
    for name, value in (
        ("OUTPUT_DIR", s.output_dir),
        ("FB_PAGESROOTDIR", s.pagesrootdir),
        ("MAX_AGE_MINUTES", s.max_age_minutes),
        ("WEBAPI_MAX_AGE_MINUTES", s.webapi_max_age_minutes),
    ):
        logger.info("{: <24}= {}", name, value)

    os.umask(0o077)  # dumps and logs may contain secrets
    s.output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.parent.mkdir(parents=True, exist_ok=True)

    runner = Runner()
    _acquire(runner, s, force, env_file)
    logger.info("--- Analysis Cache ---")
    runner.step("analysis_cache", warm_cache, s.pagesrootdir, logfile, cache_dir)

    logger.info("=== fbmon run finished - total runtime: {}s ===", int(time.monotonic() - t0))
    if runner.failed:
        logger.error("{} step(s) failed: {}", len(runner.failed), " ".join(runner.failed))
        return 1
    return 0
