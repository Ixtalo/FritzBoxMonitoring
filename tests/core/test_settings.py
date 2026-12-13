"""Unit tests for settings."""

from pathlib import Path

from pydantic import SecretStr, ValidationError
import pytest

from fritzboxmonitoring.core import settings as settings_mod
from fritzboxmonitoring.core.settings import Settings, load_settings


_DEFAULT_PROJECT_ROOT = settings_mod.PROJECT_ROOT


@pytest.fixture(autouse=True)
def _isolate(clean_env, monkeypatch, tmp_path):
    """No real .env: run in empty cwd and isolated project root."""
    cwd = tmp_path / "cwd"
    project = tmp_path / "project"
    cwd.mkdir()
    project.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(settings_mod, "PROJECT_ROOT", project)


class TestDefaults:
    """Default values."""

    def test_defaults(self, make_settings):
        s = make_settings()
        assert s.use_tls is False
        assert s.timeout == 30.0
        assert s.tls_cert is None
        assert s.webapi_url == "https://fritz.box"
        assert s.pagesrootdir == settings_mod.PROJECT_ROOT / "output" / "7590"
        assert s.output_dir == settings_mod.PROJECT_ROOT / "output"
        assert s.max_age_minutes == 10
        assert s.webapi_max_age_minutes == 10
        assert s.output_owner == ""
        assert s.stale_alert_hours == 24

    def test_password_is_secret(self, make_settings):
        s = make_settings()
        assert isinstance(s.password, SecretStr)
        assert s.password.get_secret_value() == "p"

    def test_config(self):
        cfg = Settings.model_config
        assert cfg["env_prefix"] == "FB_"
        assert cfg["env_file"] == ".env"
        assert cfg["extra"] == "ignore"


class TestEnv:
    """Values from the process environment."""

    def test_env_values(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "192.168.0.1")
        monkeypatch.setenv("FB_USER", "me")
        monkeypatch.setenv("FB_PASS", "secret")
        monkeypatch.setenv("FB_USE_TLS", "true")
        monkeypatch.setenv("FB_TIMEOUT", "5")
        monkeypatch.setenv("FB_TLS_CERT", "/x/c.pem")
        monkeypatch.setenv("FB_WEBAPI_URL", "https://other")
        monkeypatch.setenv("FB_PAGESROOTDIR", "/data/pages")
        s = load_settings(None)
        assert s.address == "192.168.0.1"
        assert s.user == "me"
        assert s.password.get_secret_value() == "secret"
        assert s.use_tls is True
        assert s.timeout == 5.0
        assert s.tls_cert == Path("/x/c.pem")
        assert s.webapi_url == "https://other"
        assert s.pagesrootdir == Path("/data/pages")


class TestEnvFile:
    """Values from an env file."""

    def test_env_file(self, tmp_path):
        env = tmp_path / "my.env"
        env.write_text("FB_ADDRESS=fb\nFB_USER=u\nFB_PASS=pw\nFB_TIMEOUT=7\nOTHER=ignored\n")
        s = load_settings(env)
        assert s.address == "fb"
        assert s.password.get_secret_value() == "pw"
        assert s.timeout == 7.0

    def test_process_env_wins(self, monkeypatch, tmp_path):
        env = tmp_path / "my.env"
        env.write_text("FB_ADDRESS=file\nFB_USER=u\nFB_PASS=pw\n")
        monkeypatch.setenv("FB_ADDRESS", "proc")
        assert load_settings(env).address == "proc"

    def test_none_uses_env_only(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "a")
        monkeypatch.setenv("FB_USER", "u")
        monkeypatch.setenv("FB_PASS", "p")
        assert load_settings(None).address == "a"


class TestValidation:
    """Missing required fields."""

    def test_missing_all(self):
        with pytest.raises(ValidationError) as exc:
            load_settings(None)
        missing = {e["loc"][0] for e in exc.value.errors()}
        assert missing == {"address", "user", "FB_PASS"}  # alias is reported for password

    def test_missing_password(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "a")
        monkeypatch.setenv("FB_USER", "u")
        with pytest.raises(ValidationError):
            load_settings(None)

    def test_password_fallback_name(self, monkeypatch):
        monkeypatch.setenv("FB_ADDRESS", "a")
        monkeypatch.setenv("FB_USER", "u")
        monkeypatch.setenv("FB_PASSWORD", "fallback")
        assert load_settings(None).password.get_secret_value() == "fallback"

    def test_load_settings_exported(self):
        assert callable(settings_mod.load_settings)


class TestSecrecy:
    """Password must not leak."""

    def test_repr_and_str(self, make_settings):
        s = make_settings(password="topsecret")
        assert "topsecret" not in repr(s)
        assert "topsecret" not in str(s)


class TestPipelineSettings:
    """Unprefixed pipeline variables."""

    def test_overrides(self, monkeypatch, tmp_path, make_settings):
        monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "o"))
        monkeypatch.setenv("MAX_AGE_MINUTES", "3")
        monkeypatch.setenv("FB_WEBAPI_URL", "https://x")
        monkeypatch.setenv("OUTPUT_OWNER", "a:b")
        monkeypatch.setenv("STALE_ALERT_HOURS", "0")
        s = make_settings()
        assert s.output_dir == tmp_path / "o"
        assert s.max_age_minutes == 3
        assert s.webapi_max_age_minutes == 3
        assert s.pagesrootdir == tmp_path / "o" / "7590"
        assert s.webapi_url == "https://x"
        assert s.output_owner == "a:b"
        assert s.stale_alert_hours == 0

    def test_webapi_age_and_pagesroot_explicit(self, monkeypatch, make_settings):
        monkeypatch.setenv("MAX_AGE_MINUTES", "3")
        monkeypatch.setenv("WEBAPI_MAX_AGE_MINUTES", "60")
        monkeypatch.setenv("FB_PAGESROOTDIR", "/p")
        s = make_settings()
        assert s.webapi_max_age_minutes == 60
        assert s.pagesrootdir == Path("/p")

    def test_unrelated_env_ignored(self, monkeypatch, make_settings):
        monkeypatch.setenv("SOMETHING_ELSE", "1")
        make_settings()


class TestProjectRootResolution:
    """Resolve .env and relative paths against PROJECT_ROOT."""

    def test_project_root_default(self):
        assert Path(settings_mod.__file__).resolve().parent.parent.parent == _DEFAULT_PROJECT_ROOT

    def test_resolve_project_path_relative_and_absolute(self):
        assert settings_mod.resolve_project_path(Path("./output")) == settings_mod.PROJECT_ROOT / "output"
        assert settings_mod.resolve_project_path(Path("sub/file")) == settings_mod.PROJECT_ROOT / "sub" / "file"
        assert settings_mod.resolve_project_path(Path("/abs/path")) == Path("/abs/path")

    def test_resolve_env_file_cwd_wins_over_project_root(self):
        (Path.cwd() / ".env").write_text("FB_ADDRESS=cwd\n")
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=project\n")
        assert settings_mod.resolve_env_file(None) == Path(".env")

    def test_resolve_env_file_falls_back_to_project_root(self):
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=project\n")
        assert settings_mod.resolve_env_file(None) == settings_mod.PROJECT_ROOT / ".env"

    def test_resolve_env_file_none_when_missing(self):
        assert settings_mod.resolve_env_file(None) is None

    def test_resolve_env_file_explicit_no_fallback(self, tmp_path):
        (settings_mod.PROJECT_ROOT / ".env").write_text("FB_ADDRESS=project\n")
        assert settings_mod.resolve_env_file(tmp_path / "missing.env") is None
        explicit = tmp_path / "custom.env"
        explicit.write_text("FB_ADDRESS=custom\n")
        assert settings_mod.resolve_env_file(explicit) == explicit

    def test_relative_settings_paths_resolved_against_project_root(self, monkeypatch, make_settings):
        monkeypatch.setenv("OUTPUT_DIR", "./out")
        monkeypatch.setenv("FB_PAGESROOTDIR", "./pages")
        monkeypatch.setenv("FB_TLS_CERT", "./cert.pem")
        s = make_settings()
        assert s.output_dir == settings_mod.PROJECT_ROOT / "out"
        assert s.pagesrootdir == settings_mod.PROJECT_ROOT / "pages"
        assert s.tls_cert == settings_mod.PROJECT_ROOT / "cert.pem"

    def test_absolute_settings_paths_unchanged(self, monkeypatch, make_settings):
        monkeypatch.setenv("OUTPUT_DIR", "/abs/out")
        monkeypatch.setenv("FB_PAGESROOTDIR", "/abs/pages")
        monkeypatch.setenv("FB_TLS_CERT", "/abs/cert.pem")
        s = make_settings()
        assert s.output_dir == Path("/abs/out")
        assert s.pagesrootdir == Path("/abs/pages")
        assert s.tls_cert == Path("/abs/cert.pem")
