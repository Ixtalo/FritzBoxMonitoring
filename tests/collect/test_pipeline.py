"""Unit tests for the pipeline (``fbmon run``)."""

# pylint: disable=missing-function-docstring, missing-class-docstring, protected-access

import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest

from fritzboxmonitoring.collect import pipeline


def make_file(path: Path, age_hours: float = 0.0, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    ts = time.time() - age_hours * 3600
    os.utime(path, (ts, ts))
    return path


class TestIsFresh:
    def test_missing_is_not_fresh(self, tmp_path):
        assert pipeline.is_fresh(tmp_path / "nope", 10, False) is False

    def test_young_is_fresh(self, tmp_path):
        f = make_file(tmp_path / "a")
        assert pipeline.is_fresh(f, 10, False) is True

    def test_old_is_not_fresh(self, tmp_path):
        f = make_file(tmp_path / "a", age_hours=1)
        assert pipeline.is_fresh(f, 10, False) is False

    def test_force_overrides(self, tmp_path):
        f = make_file(tmp_path / "a")
        assert pipeline.is_fresh(f, 10, True) is False

    def test_directory(self, tmp_path):
        assert pipeline.is_fresh(tmp_path, 10, False) is True


class TestCheckStale:
    @pytest.fixture
    def runner(self):
        return pipeline.Runner()

    def test_fresh_file_ok(self, runner, tmp_path, caplog):
        f = make_file(tmp_path / "a.gz", 1)
        pipeline.check_stale(runner, "lbl", 24, [f])
        assert runner.failed == []
        assert "STALE" not in caplog.text

    def test_old_file_flagged(self, runner, tmp_path, caplog):
        f = make_file(tmp_path / "a.gz", 37)
        pipeline.check_stale(runner, "lbl", 24, [f])
        assert "STALE" in caplog.text
        assert "37h" in caplog.text
        assert runner.failed == ["lbl_stale"]

    def test_missing_file_flagged(self, runner, tmp_path, caplog):
        pipeline.check_stale(runner, "lbl", 24, [tmp_path / "nope.gz"])
        assert "STALE: no data found" in caplog.text
        assert runner.failed == ["lbl_stale"]

    def test_disabled_with_zero(self, runner, tmp_path, caplog):
        f = make_file(tmp_path / "a.gz", 1000)
        pipeline.check_stale(runner, "lbl", 0, [f])
        assert runner.failed == []
        assert caplog.text == ""

    def test_newest_of_several_is_used(self, runner, tmp_path):
        old = make_file(tmp_path / "2026-01-01_fritzbox-data.zip", 500)
        new = make_file(tmp_path / "2026-06-01_fritzbox-data.zip", 2)
        pipeline.check_stale(runner, "dump", 24, [old, new])
        assert runner.failed == []

    def test_empty_list_flagged(self, runner):
        pipeline.check_stale(runner, "dump", 24, [])
        assert runner.failed == ["dump_stale"]

    def test_does_not_modify_files(self, runner, tmp_path):
        f = make_file(tmp_path / "a.gz", 50)
        before = f.stat().st_mtime
        pipeline.check_stale(runner, "lbl", 24, [f])
        assert f.stat().st_mtime == before
        assert [p.name for p in tmp_path.iterdir()] == ["a.gz"]


class TestChownNeeded:
    @pytest.fixture
    def tree(self, tmp_path):
        (tmp_path / "sub").mkdir()
        (tmp_path / "a.txt").write_text("a")
        (tmp_path / "sub" / "other.txt").write_text("b")
        return tmp_path

    @pytest.fixture
    def chowns(self, monkeypatch):
        calls = []
        monkeypatch.setattr(os, "chown", lambda p, u, g, **kw: calls.append((Path(p).name, u, g, kw)))
        return calls

    @staticmethod
    def fake_ids(monkeypatch, uid, gid):
        monkeypatch.setattr(pipeline.pwd, "getpwnam", lambda n: SimpleNamespace(pw_uid=uid, pw_gid=gid))
        monkeypatch.setattr(pipeline.grp, "getgrnam", lambda n: SimpleNamespace(gr_gid=gid))

    def test_matching_owner_untouched(self, tree, chowns, monkeypatch):
        self.fake_ids(monkeypatch, os.getuid(), os.getgid())
        assert pipeline.chown_needed(tree, "u:g") == 0
        assert chowns == []

    def test_only_differing_entries(self, tree, chowns, monkeypatch):
        self.fake_ids(monkeypatch, os.getuid(), os.getgid())
        real = os.lstat

        def fake_lstat(p):
            st = real(p)
            if str(p).endswith("other.txt"):
                return SimpleNamespace(st_uid=st.st_uid + 1, st_gid=st.st_gid)
            return st

        monkeypatch.setattr(pipeline, "_lstat", fake_lstat)
        assert pipeline.chown_needed(tree, "u:g") == 1
        assert [c[0] for c in chowns] == ["other.txt"]
        assert chowns[0][3] == {"follow_symlinks": False}

    def test_includes_directory_itself(self, tree, chowns, monkeypatch):
        self.fake_ids(monkeypatch, os.getuid() + 1, os.getgid())
        assert pipeline.chown_needed(tree, "u") == 4
        assert tree.name in [c[0] for c in chowns]

    def test_user_only_keeps_group(self, tree, chowns, monkeypatch):
        self.fake_ids(monkeypatch, os.getuid() + 1, os.getgid() + 1)
        pipeline.chown_needed(tree, "u")
        assert {c[2] for c in chowns} == {-1}
        assert {c[1] for c in chowns} == {os.getuid() + 1}

    def test_user_and_group(self, tree, chowns, monkeypatch):
        self.fake_ids(monkeypatch, os.getuid(), os.getgid() + 1)
        assert pipeline.chown_needed(tree, "u:g") == 4
        assert {(c[1], c[2]) for c in chowns} == {(os.getuid(), os.getgid() + 1)}


class TestRunner:
    def test_success(self, caplog):
        r = pipeline.Runner()
        assert r.step("ok", lambda: 0) is True
        assert r.step("none", lambda: None) is True
        assert r.failed == []
        assert "ok completed in" in caplog.text

    def test_nonzero_is_failure(self, caplog):
        r = pipeline.Runner()
        assert r.step("bad", lambda: 3) is False
        assert r.failed == ["bad"]
        assert "bad FAILED (exit code 3)" in caplog.text

    def test_exception_is_failure(self, caplog):
        def boom():
            raise RuntimeError("boom")

        r = pipeline.Runner()
        assert r.step("exc", boom) is False
        assert r.failed == ["exc"]
        assert "exc FAILED" in caplog.text

    def test_args_passed_and_continues(self):
        r = pipeline.Runner()
        seen = []
        r.step("a", lambda x, y: seen.append((x, y)), 1, 2)
        r.step("b", lambda: 1)
        r.step("c", lambda: 0)
        assert seen == [(1, 2)]
        assert r.failed == ["b"]


class TestRunPipeline:
    @pytest.fixture(autouse=True)
    def isolate(self, monkeypatch, tmp_path):
        """Private environment/umask/cwd; no real subprocesses."""
        monkeypatch.setattr(os, "environ", os.environ.copy())
        for n in [n for n in os.environ if n.startswith("FB_")] + [
            "OUTPUT_DIR",
            "MAX_AGE_MINUTES",
            "WEBAPI_MAX_AGE_MINUTES",
            "TEMP",
            "OUTPUT_OWNER",
        ]:
            os.environ.pop(n, None)
        old_umask = os.umask(0o022)
        monkeypatch.chdir(tmp_path)
        self.cmds: list[tuple[list[str], dict]] = []
        self.rc: dict[str, int] = {}

        def fake_run(cmd, **kwargs):
            cmd = [str(c) for c in cmd]
            self.cmds.append((cmd, kwargs))
            out = kwargs.get("stdout")
            if hasattr(out, "write"):
                out.write(b"data\n")
            key = next((k for k in self.rc if k in " ".join(cmd)), None)
            return subprocess.CompletedProcess(cmd, self.rc.get(key, 0))

        monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
        self.warmed: list[tuple] = []
        monkeypatch.setattr(pipeline, "warm_cache", lambda *a: self.warmed.append(a) or 0)
        yield
        os.umask(old_umask)

    def test_cache_warmed_after_acquisition(self, settings):
        pipeline.run_pipeline(settings)
        assert len(self.warmed) == 1
        pages, logfile, cache_dir = self.warmed[0]
        assert pages == settings.pagesrootdir
        assert logfile == settings.output_dir / "fritzbox_logs.gz"
        assert cache_dir == pipeline.default_cache_dir()

    def test_cache_failure_is_recorded(self, settings, monkeypatch, caplog):
        def boom(*a):
            raise RuntimeError("broken dump")

        monkeypatch.setattr(pipeline, "warm_cache", boom)
        assert pipeline.run_pipeline(settings) == 1
        assert "analysis_cache raised RuntimeError" in caplog.text

    @pytest.fixture
    def settings(self, tmp_path, make_settings, monkeypatch):
        monkeypatch.setenv("TEMP", str(tmp_path / "tmp"))
        return make_settings(OUTPUT_DIR=tmp_path / "output")

    def joined(self):
        return [" ".join(c) for c, _ in self.cmds]

    def test_all_steps_run(self, settings):
        pipeline.run_pipeline(settings)
        j = self.joined()
        assert any("webapi-dump" in c for c in j)
        for forbidden in ("loginfos", "myip", "tr064", "devicelog", "nbconvert"):
            assert not any(forbidden in c for c in j), forbidden
        assert not hasattr(pipeline, "NOTEBOOKS")
        assert not hasattr(pipeline, "gz_append")

    def test_stale_alert_makes_failure(self, settings):
        # nothing is ever written to the (faked) pages dir -> webapi_dump_stale
        assert pipeline.run_pipeline(settings) == 1

    def test_chown_runs_only_with_owner(self, settings, monkeypatch):
        called = []
        monkeypatch.setattr(pipeline, "chown_needed", lambda *a: called.append(a) or 0)
        pipeline.run_pipeline(settings)
        assert called == []
        settings.output_owner = "u:g"
        pipeline.run_pipeline(settings)
        assert len(called) == 1

    def test_chown_succeeds_when_entries_changed(self, settings, monkeypatch, caplog):
        settings.pagesrootdir.mkdir(parents=True)
        make_file(settings.pagesrootdir / "2026-12-10_fritzbox-data.zip")
        settings.output_owner = "u:g"
        monkeypatch.setattr(pipeline, "chown_needed", lambda *_a: 3)
        assert pipeline.run_pipeline(settings) == 0
        assert "chown FAILED" not in caplog.text
        assert "chown completed in" in caplog.text

    def test_chown_exception_is_recorded_as_failure(self, settings, monkeypatch, caplog):
        settings.pagesrootdir.mkdir(parents=True)
        make_file(settings.pagesrootdir / "2026-12-10_fritzbox-data.zip")
        settings.output_owner = "u:g"

        def fail_chown(*_a):
            raise PermissionError("operation not permitted")

        monkeypatch.setattr(pipeline, "chown_needed", fail_chown)
        assert pipeline.run_pipeline(settings) == 1
        assert "chown raised PermissionError" in caplog.text
        assert "chown FAILED" in caplog.text

    def test_failure_returns_one_and_continues(self, settings, caplog):
        self.rc["webapi-dump"] = 2
        assert pipeline.run_pipeline(settings) == 1
        assert "webapi_dump FAILED" in caplog.text
        assert "step(s) failed" in caplog.text
        assert len(self.warmed) == 1

    def test_fresh_targets_skipped_unless_force(self, settings):
        settings.pagesrootdir.mkdir(parents=True)
        make_file(settings.pagesrootdir / "x_fritzbox-data.zip")
        assert pipeline.run_pipeline(settings) == 0
        assert self.cmds == []
        pipeline.run_pipeline(settings, force=True)
        assert any("webapi-dump" in c for c in self.joined())

    def test_always_write_only_with_force(self, settings):
        pipeline.run_pipeline(settings)
        assert not any("--always-write" in c for c in self.joined())
        self.cmds.clear()
        pipeline.run_pipeline(settings, force=True)
        dump = next(c for c in self.joined() if "webapi-dump" in c)
        assert "--always-write" in dump
        assert f"--output={settings.pagesrootdir}" in dump
        assert dump.endswith("https://fritz.box")

    def test_environment_exported(self, settings):
        pipeline.run_pipeline(settings)
        assert "FRITZ_PASSWORD" not in os.environ

    def test_secrets_not_logged(self, make_settings, tmp_path, caplog):
        settings = make_settings(user="me", password="s3cr3t_pw_val", address="box", OUTPUT_DIR=tmp_path / "output")
        pipeline.run_pipeline(settings)
        assert "s3cr3t_pw_val" not in caplog.text

    def test_subcommands_receive_env_file_option(self, settings, tmp_path):
        envfile = tmp_path / "my.env"
        envfile.write_text("FB_ADDRESS=fb\n")
        pipeline.run_pipeline(settings, env_file=envfile)
        py_cmds = [c for c, _ in self.cmds if c[0] == pipeline.sys.executable]
        assert len(py_cmds) == 1
        for cmd in py_cmds:
            assert cmd[1:5] == ["-m", "fritzboxmonitoring", "--env-file", str(envfile)]

    def test_env_file_loaded_without_override(self, settings, tmp_path, monkeypatch):
        envfile = tmp_path / "my.env"
        envfile.write_text("FB_FROM_FILE=yes\nFB_KEEP=file\n")
        monkeypatch.setenv("FB_KEEP", "env")
        pipeline.run_pipeline(settings, env_file=envfile)
        assert os.environ["FB_FROM_FILE"] == "yes"
        assert os.environ["FB_KEEP"] == "env"

    def test_path_prepended_with_interpreter_dir(self, settings):
        pipeline.run_pipeline(settings)
        assert os.environ["PATH"].split(os.pathsep)[0] == str(Path(pipeline.sys.executable).parent)


class TestWarmCache:
    def test_loads_dataset_into_cache_dir(self, monkeypatch, tmp_path):
        from fritzboxmonitoring.analysis import dataset  # noqa: PLC0415

        seen = {}

        def fake_load(cls, config, cache_dir=None, workers=None):
            seen.update(config=config, cache_dir=cache_dir)
            return object()

        monkeypatch.setattr(dataset.Dataset, "load", classmethod(fake_load))
        logfile = tmp_path / "log.gz"
        logfile.write_bytes(b"")
        assert pipeline.warm_cache(tmp_path / "pages", logfile, tmp_path / "cache") == 0
        assert seen["cache_dir"] == tmp_path / "cache"
        assert seen["config"].pages_root_dir == tmp_path / "pages"
        assert seen["config"].log_file == logfile

    def test_missing_logfile_is_ignored(self, monkeypatch, tmp_path):
        from fritzboxmonitoring.analysis import dataset  # noqa: PLC0415

        seen = {}
        monkeypatch.setattr(dataset.Dataset, "load", classmethod(lambda cls, config, **kw: seen.update(config=config)))
        pipeline.warm_cache(tmp_path / "pages", tmp_path / "missing.gz", tmp_path / "cache")
        assert seen["config"].log_file is None
