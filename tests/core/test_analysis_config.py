"""Tests for analysis.config module."""

from pathlib import Path

import pytest

from fritzboxmonitoring.core import settings as settings_mod
from fritzboxmonitoring.core.settings import AnalysisConfig


def test_from_env_defaults(monkeypatch):
    """Default config when no env vars are set."""
    monkeypatch.delenv("FB_PAGESROOTDIR", raising=False)
    monkeypatch.delenv("FB_LOGFILE", raising=False)
    monkeypatch.delenv("OUTPUT_DIR", raising=False)
    config = AnalysisConfig.from_env(dotenv_path="/nonexistent/.env")
    assert config.pages_root_dir == settings_mod.PROJECT_ROOT / "output/7590"
    assert config.log_file is None
    assert config.output_dir == settings_mod.PROJECT_ROOT / "output"


def test_from_env_custom(monkeypatch, tmp_path):
    """Config with custom env vars."""
    monkeypatch.setenv("FB_PAGESROOTDIR", str(tmp_path / "pages"))
    monkeypatch.setenv("FB_LOGFILE", str(tmp_path / "log.gz"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    config = AnalysisConfig.from_env(dotenv_path="/nonexistent/.env")
    assert config.pages_root_dir == tmp_path / "pages"
    assert config.log_file == tmp_path / "log.gz"
    assert config.output_dir == tmp_path / "out"


def test_validate_missing_dir():
    """Validate raises for missing directory."""
    config = AnalysisConfig(pages_root_dir=Path("/nonexistent/path"))
    with pytest.raises(FileNotFoundError):
        config.validate()


def test_validate_missing_logfile(tmp_path):
    """Validate raises for missing log file."""
    config = AnalysisConfig(
        pages_root_dir=tmp_path,
        log_file=tmp_path / "nonexistent.gz",
    )
    with pytest.raises(FileNotFoundError):
        config.validate()


def test_validate_success(tmp_path):
    """Successful validation does not raise."""
    log_file = tmp_path / "test.gz"
    log_file.touch()
    config = AnalysisConfig(pages_root_dir=tmp_path, log_file=log_file)
    config.validate()


def test_get_zip_files(tmp_path):
    """ZIP file discovery and sorting."""
    (tmp_path / "2024-01-01_120000_fritzbox-data.zip").touch()
    (tmp_path / "2024-01-02_120000_fritzbox-data.zip").touch()
    (tmp_path / "other.txt").touch()
    config = AnalysisConfig(pages_root_dir=tmp_path)
    zips = config.get_zip_files()
    assert len(zips) == 2
    assert zips[0].name < zips[1].name


def test_get_zip_files_empty(tmp_path):
    """No ZIP files found."""
    config = AnalysisConfig(pages_root_dir=tmp_path)
    assert config.get_zip_files() == []


class TestProjectRootResolution:
    """Resolve .env and relative paths against PROJECT_ROOT."""

    @pytest.fixture(autouse=True)
    def _isolate(self, clean_env, monkeypatch, tmp_path):
        cwd = tmp_path / "cwd"
        project = tmp_path / "project"
        cwd.mkdir()
        project.mkdir()
        monkeypatch.chdir(cwd)
        monkeypatch.setattr(settings_mod, "PROJECT_ROOT", project)
        monkeypatch.delenv("FB_LOGFILE", raising=False)

    def test_from_env_falls_back_to_project_root_dotenv(self, monkeypatch):
        (settings_mod.PROJECT_ROOT / ".env").write_text(
            "FB_PAGESROOTDIR=./pages\nFB_LOGFILE=./logs.gz\nOUTPUT_DIR=./out\n"
        )
        config = AnalysisConfig.from_env()
        try:
            assert config.pages_root_dir == settings_mod.PROJECT_ROOT / "pages"
            assert config.log_file == settings_mod.PROJECT_ROOT / "logs.gz"
            assert config.output_dir == settings_mod.PROJECT_ROOT / "out"
        finally:
            monkeypatch.delenv("FB_PAGESROOTDIR", raising=False)
            monkeypatch.delenv("FB_LOGFILE", raising=False)
            monkeypatch.delenv("OUTPUT_DIR", raising=False)

    def test_from_env_relative_paths_use_project_root(self, monkeypatch):
        monkeypatch.setenv("FB_PAGESROOTDIR", "./pages")
        monkeypatch.setenv("FB_LOGFILE", "sub/logs.gz")
        monkeypatch.setenv("OUTPUT_DIR", "./out")
        config = AnalysisConfig.from_env(dotenv_path="/nonexistent/.env")
        assert config.pages_root_dir == settings_mod.PROJECT_ROOT / "pages"
        assert config.log_file == settings_mod.PROJECT_ROOT / "sub" / "logs.gz"
        assert config.output_dir == settings_mod.PROJECT_ROOT / "out"

    def test_from_env_explicit_missing_dotenv_no_fallback(self, tmp_path):
        (settings_mod.PROJECT_ROOT / ".env").write_text("OUTPUT_DIR=./fromproject\n")
        config = AnalysisConfig.from_env(dotenv_path=tmp_path / "missing.env")
        assert config.output_dir == settings_mod.PROJECT_ROOT / "output"
