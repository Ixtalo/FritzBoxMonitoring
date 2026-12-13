import os
from pathlib import Path

import pytest

from fritzboxmonitoring.core.settings import AnalysisConfig
from fritzboxmonitoring.webapp import data


@pytest.fixture
def config(tmp_path: Path) -> AnalysisConfig:
    pages = tmp_path / "pages"
    pages.mkdir()
    log = tmp_path / "log.gz"
    log.write_bytes(b"x")
    return AnalysisConfig(pages_root_dir=pages, log_file=log, output_dir=tmp_path)


class TestDataFingerprint:
    def test_stable_without_changes(self, config):
        assert data.data_fingerprint(config) == data.data_fingerprint(config)

    def test_changes_when_dump_added(self, config):
        before = data.data_fingerprint(config)
        new = config.pages_root_dir / "2026-12-11_000000_fritzbox-data.zip"
        new.write_bytes(b"zip")
        os.utime(config.pages_root_dir, ns=(1, 10**18))
        assert data.data_fingerprint(config) != before

    def test_changes_when_log_updated(self, config):
        before = data.data_fingerprint(config)
        os.utime(config.log_file, ns=(1, 10**18))
        assert data.data_fingerprint(config) != before

    def test_missing_paths_do_not_raise(self, tmp_path):
        cfg = AnalysisConfig(pages_root_dir=tmp_path / "nope", log_file=None, output_dir=tmp_path)
        assert data.data_fingerprint(cfg) == data.data_fingerprint(cfg)


class TestLoadDataset:
    def test_reloads_only_when_fingerprint_changes(self, monkeypatch, config):
        data.reload()
        loads = []
        monkeypatch.setattr(data.AnalysisConfig, "from_env", classmethod(lambda cls: config))
        monkeypatch.setattr(
            data.Dataset, "load", classmethod(lambda cls, cfg, workers=None: loads.append((cfg, workers)) or object())
        )
        first = data.load_dataset()
        assert data.load_dataset() is first
        assert len(loads) == 1
        assert loads[0][1] == 1  # never a process pool inside Streamlit
        os.utime(config.log_file, ns=(1, 10**18))
        assert data.load_dataset() is not first
        assert len(loads) == 2
        data.reload()

    def test_figure_cache_key_follows_dataset(self):
        a, b = object(), object()
        assert data.dataset_key(a) != data.dataset_key(b)
        assert data.dataset_key(a) == data.dataset_key(a)
