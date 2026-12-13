"""Application and analysis settings (environment variables / env file)."""

from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_TIMEOUT = 30.0
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def resolve_project_path(path: Path) -> Path:
    """Resolve a relative path against ``PROJECT_ROOT``; leave absolute paths unchanged."""
    return path if path.is_absolute() else PROJECT_ROOT / path


def resolve_env_file(env_file: Path | None = None) -> Path | None:
    """Resolve an env file path.

    If ``env_file`` is given explicitly, return it only if it exists (no fallback).
    Otherwise check ``.env`` in the current working directory first, then ``PROJECT_ROOT / ".env"``.
    """
    if env_file is not None:
        return env_file if env_file.is_file() else None
    for candidate in (Path(".env"), PROJECT_ROOT / ".env"):
        if candidate.is_file():
            return candidate
    return None


class Settings(BaseSettings):
    """FritzBox connection settings, read from ``FB_*`` environment variables or an env file."""

    model_config = SettingsConfigDict(
        env_prefix="FB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    address: str
    user: str
    # FB_PASS is the primary name, FB_PASSWORD is accepted as well
    password: SecretStr = Field(validation_alias=AliasChoices("FB_PASS", "FB_PASSWORD"))
    use_tls: bool = False
    timeout: float = DEFAULT_TIMEOUT
    tls_cert: Path | None = None
    webapi_url: str = "https://fritz.box"
    # pipeline settings: plain (unprefixed) environment variable names
    output_dir: Path = Field(default_factory=lambda: PROJECT_ROOT / "output", validation_alias="OUTPUT_DIR")
    max_age_minutes: int = Field(default=10, validation_alias="MAX_AGE_MINUTES")
    webapi_max_age_minutes: int = Field(default=0, validation_alias="WEBAPI_MAX_AGE_MINUTES")  # 0: max_age_minutes
    # default: <output_dir>/7590 (filled in by the validator, so it is always a Path afterwards)
    pagesrootdir: Path = Field(default=None, validate_default=False, validation_alias="FB_PAGESROOTDIR")  # type: ignore[assignment]
    output_owner: str = Field(default="", validation_alias="OUTPUT_OWNER")
    stale_alert_hours: int = Field(default=24, validation_alias="STALE_ALERT_HOURS")

    @model_validator(mode="after")
    def _fill_defaults(self) -> "Settings":
        self.output_dir = resolve_project_path(self.output_dir)
        if self.tls_cert is not None:
            self.tls_cert = resolve_project_path(self.tls_cert)
        if not self.webapi_max_age_minutes:
            self.webapi_max_age_minutes = self.max_age_minutes
        if self.pagesrootdir is None:
            self.pagesrootdir = self.output_dir / "7590"
        else:
            self.pagesrootdir = resolve_project_path(self.pagesrootdir)
        return self


def load_settings(env_file: Path | None = None) -> Settings:
    """Load the settings from the environment and an optional env file."""
    return Settings(_env_file=env_file)


@dataclass
class AnalysisConfig:
    """Central path configuration for FritzBox data analysis.

    Loads paths from environment variables (with ``.env`` support) and provides
    validation and snapshot file discovery.
    """

    pages_root_dir: Path = field(default_factory=lambda: Path("."))
    log_file: Path | None = None
    output_dir: Path = field(default_factory=lambda: Path("./output"))

    @classmethod
    def from_env(cls, dotenv_path: str | Path | None = None) -> "AnalysisConfig":
        """Create config from environment variables.

        :param dotenv_path: Path to .env file (loaded if exists; default: .env in cwd or project root).
        :return: Populated AnalysisConfig instance.
        """
        resolved = resolve_env_file(Path(dotenv_path) if dotenv_path is not None else None)
        if resolved is not None:
            load_dotenv(resolved, override=False)

        pages_root_dir = resolve_project_path(Path(os.environ.get("FB_PAGESROOTDIR", "./output/7590")))
        log_file_str = os.environ.get("FB_LOGFILE")
        log_file = resolve_project_path(Path(log_file_str)) if log_file_str else None
        output_dir = resolve_project_path(Path(os.environ.get("OUTPUT_DIR", "./output")))

        return cls(
            pages_root_dir=pages_root_dir,
            log_file=log_file,
            output_dir=output_dir,
        )

    def validate(self) -> None:
        """Validate that required paths exist.

        :raises FileNotFoundError: If a required path does not exist.
        """
        if not self.pages_root_dir.is_dir():
            raise FileNotFoundError(f"Pages root directory not found: {self.pages_root_dir.resolve()}")
        if self.log_file and not self.log_file.exists():
            raise FileNotFoundError(f"Log file not found: {self.log_file.resolve()}")

    def get_zip_files(self, pattern: str = "*_fritzbox-data.zip") -> list[Path]:
        """Get all data ZIP files sorted by name (i.e., by timestamp).

        :param pattern: Glob pattern for ZIP files.
        :return: Sorted list of ZIP file paths.
        """
        return sorted(self.pages_root_dir.glob(pattern))

    def get_html_files(self, suffix: str) -> list[Path]:
        """Get all HTML files matching a suffix pattern, sorted by date prefix.

        :param suffix: File name suffix, e.g., 'dslinfo_dsl.html'.
        :return: Sorted list of matching HTML file paths.
        """
        return sorted(self.pages_root_dir.rglob(f"*_{suffix}"))
