"""Tests for analysis.cache.SnapshotCache."""

from concurrent.futures.process import BrokenProcessPool
import os
from pathlib import Path
import pickle

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.storage import cache as cache_mod
from fritzboxmonitoring.analysis.storage.cache import SnapshotCache, default_cache_dir, source_signature


class Counter:
    """Fake extractor counting its calls."""

    def __init__(self):
        self.calls: list[Path] = []

    def __call__(self, path: Path) -> dict[str, pd.DataFrame]:
        self.calls.append(path)
        return {"x": pd.DataFrame({"v": [len(self.calls)]})}


@pytest.fixture
def sources(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    paths = []
    for i in range(3):
        p = root / f"2024-01-0{i + 1}_120000_fritzbox-data.zip"
        p.write_bytes(b"x" * (10 + i))
        paths.append(p)
    return paths


class TestDefaultDir:
    def test_uses_standard_tempdir(self, monkeypatch):
        monkeypatch.setattr(cache_mod.tempfile, "gettempdir", lambda: "/tmp/zzz")
        assert default_cache_dir() == Path("/tmp/zzz/fbmon-cache")

    def test_respects_temp_env_when_uncached(self, monkeypatch, tmp_path):
        monkeypatch.setattr(cache_mod.tempfile, "tempdir", None)
        monkeypatch.setenv("TMPDIR", str(tmp_path))
        assert default_cache_dir() == tmp_path / "fbmon-cache"


class TestSignature:
    def test_file(self, sources):
        mtime, size = source_signature(sources[0])
        assert size == 10 and mtime > 0  # noqa: PT018

    def test_directory_changes_with_content(self, tmp_path):
        d = tmp_path / "2024-01-01_120000"
        d.mkdir()
        (d / "a_dslinfo_dsl.html").write_text("abc")
        s1 = source_signature(d)
        (d / "a_dslinfo_dsl.html").write_text("abcdef")
        assert source_signature(d) != s1


class TestSnapshotCache:
    def test_cold_then_warm(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        counter = Counter()
        first = cache.load_sources(sources, workers=1, extractor=counter)
        assert len(counter.calls) == 3
        assert set(first) == set(sources)
        counter2 = Counter()
        second = cache.load_sources(sources, workers=1, extractor=counter2)
        assert counter2.calls == []
        assert second[sources[1]]["x"].equals(first[sources[1]]["x"])

    def test_only_new_or_changed_sources_are_extracted(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources, workers=1, extractor=Counter())
        sources[1].write_bytes(b"changed content")
        new = sources[0].parent / "2024-01-09_120000_fritzbox-data.zip"
        new.write_bytes(b"new")
        counter = Counter()
        cache.load_sources([*sources, new], workers=1, extractor=counter)
        assert sorted(counter.calls) == sorted([sources[1], new])

    def test_unchanged_cache_files_are_not_rewritten(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources, workers=1, extractor=Counter())
        files = sorted((tmp_path / "cache").glob("*.pkl"))
        before = {f: f.stat().st_mtime_ns for f in files}
        for f in files:
            os.utime(f, ns=(1_000_000_000, 1_000_000_000))
        cache.load_sources(sources, workers=1, extractor=Counter())
        assert all(f.stat().st_mtime_ns == 1_000_000_000 for f in files)
        assert len(before) == 3

    def test_stale_entries_for_removed_sources_are_deleted(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources, workers=1, extractor=Counter())
        assert len(list((tmp_path / "cache").glob("*.pkl"))) == 3
        cache.load_sources(sources[:2], workers=1, extractor=Counter())
        assert len(list((tmp_path / "cache").glob("*.pkl"))) == 2

    def test_extractor_version_invalidates(self, tmp_path, sources, monkeypatch):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources, workers=1, extractor=Counter())
        monkeypatch.setattr(cache_mod, "EXTRACTOR_VERSION", cache_mod.EXTRACTOR_VERSION + 1)
        counter = Counter()
        cache.load_sources(sources, workers=1, extractor=counter)
        assert len(counter.calls) == 3

    def test_corrupt_cache_file_is_recomputed(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources[:1], workers=1, extractor=Counter())
        (cache_file,) = (tmp_path / "cache").glob("*.pkl")
        cache_file.write_bytes(b"garbage")
        counter = Counter()
        cache.load_sources(sources[:1], workers=1, extractor=counter)
        assert len(counter.calls) == 1

    def test_missing_source_is_skipped(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        out = cache.load_sources([*sources, tmp_path / "gone.zip"], workers=1, extractor=Counter())
        assert len(out) == 3

    def test_get_or_compute(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        calls = []

        def compute(path):
            calls.append(path)
            return {"answer": 42}

        assert cache.get_or_compute("log", sources[0], compute) == {"answer": 42}
        assert cache.get_or_compute("log", sources[0], compute) == {"answer": 42}
        assert len(calls) == 1
        sources[0].write_bytes(b"different size")
        cache.get_or_compute("log", sources[0], compute)
        assert len(calls) == 2

    def test_get_or_compute_missing_file(self, tmp_path):
        cache = SnapshotCache(tmp_path / "cache")
        assert cache.get_or_compute("log", tmp_path / "nope", lambda p: 1) is None
        assert cache.get_or_compute("log", None, lambda p: 1) is None

    def test_parallel_extraction(self, tmp_path):
        """Real extractor in a process pool (empty sources yield empty dicts)."""
        paths = []
        for i in range(3):
            d = tmp_path / "src" / f"2024-01-0{i + 1}_120000"
            d.mkdir(parents=True)
            paths.append(d)
        cache = SnapshotCache(tmp_path / "cache")
        out = cache.load_sources(paths, workers=2)
        assert set(out) == set(paths)
        assert all("metadata" in v for v in out.values())

    def test_cache_files_are_pickles_with_header(self, tmp_path, sources):
        cache = SnapshotCache(tmp_path / "cache")
        cache.load_sources(sources[:1], workers=1, extractor=Counter())
        (cache_file,) = (tmp_path / "cache").glob("*.pkl")
        with cache_file.open("rb") as fh:
            header = pickle.load(fh)
        assert header["version"] == cache_mod.EXTRACTOR_VERSION
        assert header["size"] == 10


class TestProcessPoolContext:
    def test_pool_never_uses_fork(self, monkeypatch, tmp_path):
        seen = {}

        class FakePool:
            def __init__(self, max_workers=None, mp_context=None):
                seen["method"] = mp_context.get_start_method() if mp_context else "fork"

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def map(self, fn, items, chunksize=1):
                return [fn(i) for i in items]

        monkeypatch.setattr(cache_mod, "ProcessPoolExecutor", FakePool)
        paths = [tmp_path / f"{i}.zip" for i in range(3)]
        result = SnapshotCache._extract(paths, 2, lambda p: {"name": p.name})
        assert result == [{"name": p.name} for p in paths]
        assert seen["method"] != "fork"

    def test_broken_pool_falls_back_to_serial(self, monkeypatch, tmp_path):
        class BrokenPool:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def map(self, *args, **kwargs):
                raise BrokenProcessPool("child died")

        monkeypatch.setattr(cache_mod, "ProcessPoolExecutor", BrokenPool)
        paths = [tmp_path / f"{i}.zip" for i in range(3)]
        assert SnapshotCache._extract(paths, 2, lambda p: {"name": p.name}) == [{"name": p.name} for p in paths]
