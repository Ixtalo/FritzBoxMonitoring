"""Unit tests for the fbmon CLI."""

from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from fritzboxmonitoring import cli
from fritzboxmonitoring.collect import myip, pipeline
from fritzboxmonitoring.collect import tr064 as tr064_info
from fritzboxmonitoring.collect import webapi as webapi_dump
from fritzboxmonitoring.core import logging as logging_setup
from fritzboxmonitoring.core import settings as settings_mod


runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate(clean_env, monkeypatch, tmp_path):
    """Run in empty cwd and isolated project root, avoiding touching real logging."""
    cwd = tmp_path / "cwd"
    project = tmp_path / "project"
    cwd.mkdir()
    project.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(settings_mod, "PROJECT_ROOT", project)
    monkeypatch.setattr(logging_setup, "setup_logging", lambda debug=False: None)


@pytest.fixture
def env(monkeypatch):
    """Valid minimal settings via environment."""
    monkeypatch.setenv("FB_ADDRESS", "fb")
    monkeypatch.setenv("FB_USER", "u")
    monkeypatch.setenv("FB_PASS", "p")


def invoke(*args):
    return runner.invoke(cli.app, list(args))


class TestRoot:
    def test_help_without_env(self):
        result = invoke("--help")
        assert result.exit_code == 0
        for cmd in ("myip", "tr064", "webapi-dump", "run", "web"):
            assert cmd in result.output

    def test_no_args_shows_help(self):
        result = invoke()
        assert "Usage" in result.output
        assert "myip" in result.output

    def test_version(self):
        result = invoke("--version")
        assert result.exit_code == 0
        assert result.output.strip() == f"fbmon {version('fritzboxmonitoring')}"


class TestMyip:
    def test_calls_run(self, monkeypatch, env):
        calls = []
        monkeypatch.setattr(myip, "run", lambda settings: calls.append(settings) or 0)
        result = invoke("myip")
        assert result.exit_code == 0
        assert calls[0].address == "fb"

    def test_exit_code_propagated(self, monkeypatch, env):
        monkeypatch.setattr(myip, "run", lambda settings: 1)
        assert invoke("myip").exit_code == 1


class TestTr064:
    def test_default(self, monkeypatch, env):
        calls = []
        monkeypatch.setattr(tr064_info, "run", lambda s, with_devicelog=False: calls.append(with_devicelog) or 0)
        assert invoke("tr064").exit_code == 0
        assert calls == [False]

    def test_with_devicelog(self, monkeypatch, env):
        calls = []
        monkeypatch.setattr(tr064_info, "run", lambda s, with_devicelog=False: calls.append(with_devicelog) or 0)
        assert invoke("tr064", "--with-devicelog").exit_code == 0
        assert calls == [True]

    def test_exit_code_propagated(self, monkeypatch, env):
        monkeypatch.setattr(tr064_info, "run", lambda s, with_devicelog=False: 3)
        assert invoke("tr064").exit_code == 3


class TestWebapiDump:
    @pytest.fixture
    def calls(self, monkeypatch, tmp_path):
        cert = tmp_path / "c.pem"
        cert.write_text("x")
        monkeypatch.setenv("FB_TLS_CERT", str(cert))
        monkeypatch.setenv("FB_USER", "u")
        monkeypatch.setenv("FB_PASS", "p")
        monkeypatch.setenv("FB_ADDRESS", "fb")
        recorded = []
        monkeypatch.setattr(webapi_dump, "run", lambda *a, **k: recorded.append((a, k)) or 0)
        monkeypatch.setattr(webapi_dump, "create_session", lambda cert=None: ("session", cert))
        return recorded

    def test_default_url_from_settings(self, calls):
        assert invoke("webapi-dump").exit_code == 0
        assert calls[0][0][0] == "https://fritz.box"

    def test_url_from_env(self, calls, monkeypatch):
        monkeypatch.setenv("FB_WEBAPI_URL", "https://myfb")
        invoke("webapi-dump")
        assert calls[0][0][0] == "https://myfb"

    def test_explicit_url(self, calls):
        invoke("webapi-dump", "http://192.168.0.1")
        assert calls[0][0][0] == "http://192.168.0.1"

    def test_https_prefix(self, calls):
        invoke("webapi-dump", "fb")
        assert calls[0][0][0] == "https://fb"

    def test_credentials_and_options(self, calls, tmp_path):
        invoke("webapi-dump", "fb")
        args, kwargs = calls[0]
        assert args[1] == "u"
        assert args[2] == "p"
        assert kwargs["timeout"] == 30.0
        assert kwargs["session"] == ("session", tmp_path / "c.pem")
        assert kwargs["disable_api"] is False
        assert kwargs["disable_generic"] is False
        assert kwargs["disable_data"] is False
        assert kwargs["mask"] is True
        assert kwargs["tr064_settings"].address == "fb"

    def test_timeout_from_settings(self, calls, monkeypatch):
        monkeypatch.setenv("FB_TIMEOUT", "4")
        invoke("webapi-dump", "fb")
        assert calls[0][1]["timeout"] == 4.0

    def test_output_default(self, calls):
        invoke("webapi-dump", "fb")
        assert calls[0][0][3] == settings_mod.PROJECT_ROOT / "output" / "7590"

    def test_output_from_env(self, calls, monkeypatch, tmp_path):
        monkeypatch.setenv("FB_PAGESROOTDIR", str(tmp_path / "pages"))
        invoke("webapi-dump", "fb")
        assert calls[0][0][3] == tmp_path / "pages"

    def test_output_option_wins(self, calls, monkeypatch, tmp_path):
        monkeypatch.setenv("FB_PAGESROOTDIR", str(tmp_path / "pages"))
        invoke("webapi-dump", "fb", "--output", str(tmp_path / "o"))
        assert calls[0][0][3] == tmp_path / "o"

    def test_no_mask(self, calls):
        invoke("webapi-dump", "fb", "--no-mask")
        assert calls[0][1]["mask"] is False

    @pytest.mark.parametrize(
        ("flag", "key"),
        [
            ("--disable-api", "disable_api"),
            ("--disable-generic", "disable_generic"),
            ("--disable-data", "disable_data"),
        ],
    )
    def test_disable_flags(self, calls, flag, key):
        invoke("webapi-dump", "fb", flag)
        assert calls[0][1][key] is True

    def test_always_write_default(self, calls):
        invoke("webapi-dump", "fb")
        assert calls[0][1]["always_write"] is False

    def test_always_write_flag(self, calls):
        invoke("webapi-dump", "fb", "--always-write")
        assert calls[0][1]["always_write"] is True

    def test_disable_tr064_flag(self, calls):
        invoke("webapi-dump", "fb", "--disable-tr064")
        assert calls[0][1]["tr064_settings"] is None

    def test_exit_code_propagated(self, calls, monkeypatch):
        monkeypatch.setattr(webapi_dump, "run", lambda *a, **k: 5)
        assert invoke("webapi-dump", "fb").exit_code == 5

    def test_missing_credentials(self, calls, monkeypatch):
        monkeypatch.delenv("FB_PASS")
        result = invoke("webapi-dump", "fb")
        assert result.exit_code != 0
        assert "FB_PASS" in result.output
        assert not calls

    def test_missing_cert(self, calls, monkeypatch, tmp_path):
        monkeypatch.setenv("FB_TLS_CERT", str(tmp_path / "nope.pem"))
        result = invoke("webapi-dump", "fb")
        assert result.exit_code != 0
        assert "certificate" in result.output
        assert not calls


class TestEnvFile:
    def test_env_file_option(self, monkeypatch, tmp_path):
        env_file = tmp_path / "x.env"
        env_file.write_text("FB_ADDRESS=fromfile\nFB_USER=u\nFB_PASS=p\n")
        calls = []
        monkeypatch.setattr(myip, "run", lambda s: calls.append(s) or 0)
        assert invoke("--env-file", str(env_file), "myip").exit_code == 0
        assert calls[0].address == "fromfile"

    def test_missing_env_file_uses_process_env(self, monkeypatch, env, tmp_path):
        calls = []
        monkeypatch.setattr(myip, "run", lambda s: calls.append(s) or 0)
        assert invoke("--env-file", str(tmp_path / "none.env"), "myip").exit_code == 0
        assert calls[0].address == "fb"

    def test_default_falls_back_to_project_root_env(self, monkeypatch):
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=fromproject\nFB_USER=u\nFB_PASS=p\n")
        calls = []
        monkeypatch.setattr(myip, "run", lambda s: calls.append(s) or 0)
        assert invoke("myip").exit_code == 0
        assert calls[0].address == "fromproject"

    def test_cwd_env_wins_over_project_root_env(self, monkeypatch):
        (Path.cwd() / ".env").write_text("FB_ADDRESS=fromcwd\nFB_USER=u\nFB_PASS=p\n")
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=fromproject\nFB_USER=u\nFB_PASS=p\n")
        calls = []
        monkeypatch.setattr(myip, "run", lambda s: calls.append(s) or 0)
        assert invoke("myip").exit_code == 0
        assert calls[0].address == "fromcwd"

    def test_explicit_missing_env_file_does_not_fallback_to_project_root(self, tmp_path):
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=fromproject\nFB_USER=u\nFB_PASS=p\n")
        result = invoke("--env-file", str(tmp_path / "none.env"), "myip")
        assert result.exit_code == 2
        assert "FB_ADDRESS" in result.output


class TestDebug:
    @pytest.fixture
    def levels(self, monkeypatch, env):
        recorded = []
        monkeypatch.setattr(logging_setup, "setup_logging", lambda debug=False: recorded.append(debug))
        monkeypatch.setattr(myip, "run", lambda s: 0)
        return recorded

    def test_default(self, levels):
        invoke("myip")
        assert levels == [False]

    @pytest.mark.parametrize("flag", ["--debug", "-d"])
    def test_flag(self, levels, flag):
        invoke(flag, "myip")
        assert levels == [True]

    def test_envvar(self, levels, monkeypatch):
        monkeypatch.setenv("DEBUG", "1")
        invoke("myip")
        assert levels == [True]


class TestMissingSettings:
    @pytest.mark.parametrize("cmd", [["myip"], ["tr064"], ["webapi-dump", "fb"]])
    def test_exit_code_2(self, cmd):
        result = invoke(*cmd)
        assert result.exit_code == 2
        assert "FB_ADDRESS" in result.output
        assert "FB_PASS" in result.output

    def test_names_only_missing(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "a")
        monkeypatch.setenv("FB_USER", "u")
        result = invoke("myip")
        assert result.exit_code == 2
        assert "FB_PASS" in result.output
        assert "FB_ADDRESS" not in result.output


class TestPasswordFallback:
    def test_fb_password_accepted(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "a")
        monkeypatch.setenv("FB_USER", "u")
        monkeypatch.setenv("FB_PASSWORD", "p")
        monkeypatch.setattr(myip, "run", lambda s: 0)
        assert invoke("myip").exit_code == 0


class TestRun:
    @pytest.fixture
    def calls(self, monkeypatch):
        recorded = []

        def fake(settings, *, force=False, env_file=None):
            recorded.append((force, env_file))
            return 0

        monkeypatch.setattr(pipeline, "run_pipeline", fake)
        return recorded

    def test_missing_settings_fail(self, calls):
        result = invoke("run")
        assert result.exit_code != 0
        assert "Missing or invalid settings" in result.output
        assert not calls

    def test_valid_settings(self, calls, env):
        assert invoke("run").exit_code == 0
        assert calls == [(False, None)]

    def test_force_option(self, calls, env):
        assert invoke("run", "--force").exit_code == 0
        assert calls == [(True, None)]

    def test_notebooks_only_removed(self, calls, env):
        assert invoke("run", "--notebooks-only").exit_code != 0
        assert not calls

    def test_env_file_passed(self, calls, tmp_path):
        envfile = tmp_path / "x.env"
        envfile.write_text("FB_ADDRESS=fb\nFB_USER=u\nFB_PASS=p\n")
        assert invoke("--env-file", str(envfile), "run").exit_code == 0
        assert calls[0][1] == envfile

    def test_project_root_env_file_passed(self, calls):
        envfile = settings_mod.PROJECT_ROOT / ".env"
        envfile.write_text("FB_ADDRESS=fb\nFB_USER=u\nFB_PASS=p\n")
        assert invoke("run").exit_code == 0
        assert calls[0][1] == envfile

    def test_exit_code_propagated(self, monkeypatch, env):
        monkeypatch.setattr(pipeline, "run_pipeline", lambda *a, **k: 1)
        assert invoke("run").exit_code == 1

    def test_help_lists_run(self):
        assert "run" in invoke("--help").output


class TestWeb:
    KEY = "FB_WEB_TEST_ENV_FILE_KEY"

    @pytest.fixture
    def calls(self, monkeypatch):
        recorded = []

        def fake_run(cmd, **kwargs):
            recorded.append((cmd, kwargs, os.environ.get(TestWeb.KEY)))
            return subprocess.CompletedProcess(cmd, 0)

        monkeypatch.setattr(cli.subprocess, "run", fake_run)
        yield recorded
        os.environ.pop(self.KEY, None)

    @staticmethod
    def app_path():
        return Path(cli.__file__).parent / "webapp" / "app.py"

    def expected(self, address="localhost", port="8501", headless="true"):
        return [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(self.app_path()),
            "--server.address",
            address,
            "--server.port",
            port,
            "--server.headless",
            headless,
            "--browser.gatherUsageStats",
            "false",
        ]

    def test_default_command(self, calls):
        assert invoke("web").exit_code == 0
        cmd, kwargs, _ = calls[0]
        assert cmd == self.expected()
        assert kwargs.get("check") is False

    def test_address_and_port(self, calls):
        assert invoke("web", "--address", "0.0.0.0", "--port", "9000").exit_code == 0
        assert calls[0][0] == self.expected(address="0.0.0.0", port="9000")

    def test_no_headless(self, calls):
        assert invoke("web", "--no-headless").exit_code == 0
        assert calls[0][0] == self.expected(headless="false")

    def test_headless_explicit(self, calls):
        assert invoke("web", "--headless").exit_code == 0
        assert calls[0][0] == self.expected(headless="true")

    def test_exit_code_propagated(self, monkeypatch):
        monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 4))
        assert invoke("web").exit_code == 4

    def test_env_file_loaded(self, calls, tmp_path):
        envfile = tmp_path / "x.env"
        envfile.write_text(f"{self.KEY}=fromfile\n")
        assert invoke("--env-file", str(envfile), "web").exit_code == 0
        assert calls[0][2] == "fromfile"

    def test_env_file_does_not_override(self, calls, monkeypatch, tmp_path):
        envfile = tmp_path / "x.env"
        envfile.write_text(f"{self.KEY}=fromfile\n")
        monkeypatch.setenv(self.KEY, "fromenv")
        assert invoke("--env-file", str(envfile), "web").exit_code == 0
        assert calls[0][2] == "fromenv"

    def test_no_env_file_is_fine(self, calls):
        assert invoke("web").exit_code == 0
        assert calls[0][2] is None

    def test_project_root_env_file_loaded(self, calls):
        (settings_mod.PROJECT_ROOT / ".env").write_text(f"{self.KEY}=fromproject\n")
        assert invoke("web").exit_code == 0
        assert calls[0][2] == "fromproject"

    def test_demo_option(self, calls):
        assert invoke("web", "--demo").exit_code == 0
        cmd, kwargs, _ = calls[0]
        assert cmd == self.expected()
        assert kwargs["env"]["FBMON_DEMO"] == "1"
        assert kwargs["env"]["FBMON_DEMO_SEED"] == "42"

    def test_demo_seed_option(self, calls):
        assert invoke("web", "--demo", "--demo-seed", "123").exit_code == 0
        _, kwargs, _ = calls[0]
        assert kwargs["env"]["FBMON_DEMO"] == "1"
        assert kwargs["env"]["FBMON_DEMO_SEED"] == "123"

    def test_help_lists_options(self):
        result = invoke("web", "--help")
        assert result.exit_code == 0
        for needle in ("--address", "--port", "--headless", "--no-headless", "--demo", "--demo-seed"):
            assert needle in result.output
