"""Unit tests for webapi_dump (no network access)."""

from importlib.metadata import version
import io
import itertools
import json
from pathlib import Path
import re
import zipfile

import pytest
import requests

from fritzboxmonitoring.collect import webapi as gi
from fritzboxmonitoring.collect.webapi import client as webapi_client
from fritzboxmonitoring.collect.webapi import dump as webapi_dump
from fritzboxmonitoring.core import settings as settings_mod


SID_OK = "0123456789abcdef"
SID_ZERO = "0000000000000000"


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, text="{}", status_code=200):
        self.text = text
        self.status_code = status_code

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


def xml(sid=SID_ZERO, challenge="abc", block_time="0"):
    return (
        f"<SessionInfo><SID>{sid}</SID><Challenge>{challenge}</Challenge>"
        f"<BlockTime>{block_time}</BlockTime></SessionInfo>"
    )


class TestPbkdf2Hash:
    def test_known_vector(self):
        result = gi.get_pbkdf2_hash("2$10000$5A1711$2000$5A1722", "1example!")
        assert result == "5A1722$1798a1672bca7c6463d6b245f82b53703b0f50813401b03e4045a5861e689adb"


class TestMd5Hash:
    def test_format(self):
        result = gi.get_md5_hash("1234567z", "äbc")
        assert result == "1234567z-9e224a41eeefa284df7bb0f26c2913e2"


class TestVersionCheck:
    def test_supported(self):
        assert gi.check_fritzos_version("8.51") == (8, 51)

    def test_minor_out_of_range_warns(self, caplog):
        with caplog.at_level("WARNING"):
            assert gi.check_fritzos_version("8.99") == (8, 99)
        assert "minor" in caplog.text.lower()

    def test_minor_in_range_no_warning(self, caplog):
        with caplog.at_level("WARNING"):
            gi.check_fritzos_version("8.20")
        assert not caplog.records

    def test_wrong_major(self):
        with pytest.raises(RuntimeError):
            gi.check_fritzos_version("7.50")

    @pytest.mark.parametrize("text", ["", None, "8", "a.b", "8.51.1", "8."])
    def test_malformed(self, text):
        with pytest.raises(RuntimeError):
            gi.check_fritzos_version(text)


class FakeLoginSession:
    """Session answering login requests from a queue."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.verify = None

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.responses.pop(0))

    post = get


class TestGetSessionId:
    def test_pbkdf2_login(self, monkeypatch):
        sess = FakeLoginSession([xml(challenge="2$10000$5A1711$2000$5A1722"), xml(sid=SID_OK)])
        assert gi.get_session_id("https://fb", "user", "1example!", session=sess) == SID_OK
        assert sess.calls[0][1]["params"]["version"] == "2"
        assert all("timeout" in c[1] for c in sess.calls)
        sent = sess.calls[1][1].get("params") or sess.calls[1][1].get("data")
        assert sent["username"] == "user"
        assert sent["response"].startswith("5A1722$1798a167")

    def test_md5_fallback(self, monkeypatch):
        sess = FakeLoginSession([xml(challenge="1234567z"), xml(sid=SID_OK)])
        assert gi.get_session_id("https://fb", "user", "pw", session=sess) == SID_OK
        sent = sess.calls[1][1].get("params") or sess.calls[1][1].get("data")
        assert sent["response"] == gi.get_md5_hash("1234567z", "pw")

    def test_already_logged_in(self, monkeypatch):
        sess = FakeLoginSession([xml(sid=SID_OK)])
        assert gi.get_session_id("https://fb", "u", "p", session=sess) == SID_OK

    def test_failed_login_mentions_blocktime(self, monkeypatch):
        sess = FakeLoginSession([xml(challenge="1234567z"), xml(block_time="30")])
        with pytest.raises(RuntimeError, match="30"):
            gi.get_session_id("https://fb", "u", "p", session=sess)


class TestLogout:
    def test_logout_calls_url(self, monkeypatch):
        calls = []

        class S:
            verify = None

            def get(self, url, **kwargs):
                calls.append((url, kwargs))
                return FakeResponse()

        gi.logout("https://fb", SID_OK, session=S())
        url = calls[0][0] + str(calls[0][1])
        assert "login_sid.lua" in url
        assert "'logout': '1'" in url
        assert "timeout" in calls[0][1]

        assert SID_OK in url

    def test_logout_swallows_errors(self, monkeypatch):
        class S:
            verify = None

            def get(self, url, **kwargs):
                raise requests.ConnectionError("down")

        gi.logout("https://fb", SID_OK, session=S())


class FakeSession:
    """Routes requests by URL substring; failing URLs raise HTTP errors."""

    def __init__(self, fail=(), version="8.51", fail_exc=None):
        self.fail = fail
        self.version = version
        self.fail_exc = fail_exc
        self.headers = {}
        self.verify = None
        self.calls = []

    def _answer(self, method, url, kwargs):
        self.calls.append((method, url, kwargs))
        for part in self.fail:
            if part in url or part in str(kwargs.get("data", "")):
                if self.fail_exc:
                    raise self.fail_exc
                return FakeResponse("err", 400)
        if url.endswith("dino/configflags"):
            return FakeResponse(json.dumps({"CONFIG_VERSION": self.version}))
        return FakeResponse(json.dumps({"url": url}))

    def get(self, url, **kwargs):
        return self._answer("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._answer("POST", url, kwargs)


@pytest.fixture
def setup_run(monkeypatch):
    logouts = []

    def _setup(session):
        monkeypatch.setattr(webapi_client, "Session", lambda: session)
        monkeypatch.setattr(webapi_dump, "get_session_id", lambda *a, **k: SID_OK)
        monkeypatch.setattr(
            webapi_dump, "logout", lambda url, sid, session=None, **kw: logouts.append((url, sid, session))
        )
        return logouts

    return _setup


def read_zip(path):
    zips = list(path.glob("*.zip"))
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0]) as zf:
        return {n: zf.read(n).decode() for n in zf.namelist()}


class TestFetch:
    def test_success(self):
        failures = []
        resp = webapi_dump._fetch(FakeSession(), "GET", "https://fb/x", failures)
        assert resp is not None
        assert failures == []

    def test_http_error_recorded(self):
        failures = []
        resp = webapi_dump._fetch(FakeSession(fail=("/x",)), "GET", "https://fb/x", failures)
        assert resp is None
        assert failures[0]["url"] == "https://fb/x"
        assert failures[0]["status_code"] == 400
        assert failures[0]["error"]

    def test_connection_error_recorded(self):
        failures = []
        sess = FakeSession(fail=("/x",), fail_exc=requests.ConnectionError("boom"))
        assert webapi_dump._fetch(sess, "GET", "https://fb/x", failures) is None
        assert failures[0]["status_code"] is None


class TestRun:
    def test_full_run(self, tmp_path, setup_run):
        logouts = setup_run(FakeSession())
        out = tmp_path / "sub" / "dir"
        assert gi.run("https://fb", "u", "p", out) == 0
        files = read_zip(out)
        assert {"metadata.json", "generic.json", "data.json", "chan_environment.json"} <= set(files)
        assert json.loads(files["metadata.json"])["failed_endpoints"] == []
        assert [call[:2] for call in logouts] == [("https://fb", SID_OK)]

    def test_zip_filename_has_full_timestamp(self, tmp_path, setup_run):
        setup_run(FakeSession())
        assert gi.run("https://fb", "u", "p", tmp_path) == 0
        (zip_path,) = tmp_path.glob("*.zip")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{6}_fritzbox-data\.zip", zip_path.name)

    def test_boxname_endpoint_not_queried(self, tmp_path, setup_run):
        # dino/misc/boxname answers 400 on FRITZ!OS 8.51 (box name is in generic "box")
        session = FakeSession()
        setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path)
        assert not any("dino/misc/boxname" in str(call) for call in session.calls)

    def test_endpoint_failure_continues(self, tmp_path, setup_run):
        setup_run(FakeSession(fail=("dino/eventlog", "dslStat")))
        assert gi.run("https://fb", "u", "p", tmp_path) == 0
        files = read_zip(tmp_path)
        assert "dino_eventlog.json" not in files
        assert "dino_phonecalls.json" in files
        assert "dslStat.json" not in files
        assert "dslSpectrum.json" in files
        failed = json.loads(files["metadata.json"])["failed_endpoints"]
        assert len(failed) == 2
        assert all({"status_code", "error"} <= set(f) for f in failed)

    def test_wrong_major_raises_and_logs_out(self, tmp_path, setup_run):
        logouts = setup_run(FakeSession(version="7.50"))
        with pytest.raises(RuntimeError):
            gi.run("https://fb", "u", "p", tmp_path)
        assert len(logouts) == 1

    def test_generic_fallback_individual(self, tmp_path, setup_run):
        session = FakeSession(fail=("multi?ui=aura,",))
        # make the combined call fail and one element fail individually
        orig = session._answer

        def answer(method, url, kwargs):
            if url.endswith("multi?ui=tam"):
                session.calls.append((method, url, kwargs))
                return FakeResponse("bad", 400)
            return orig(method, url, kwargs)

        session._answer = answer
        setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path, disable_api=True, disable_data=True)
        files = read_zip(tmp_path)
        generic = json.loads(files["generic.json"])
        assert "aura" in generic
        assert "tam" not in generic
        failed = json.loads(files["metadata.json"])["failed_endpoints"]
        assert any("tam" in str(f) for f in failed)

    def test_disable_flags(self, tmp_path, setup_run):
        session = FakeSession()
        setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path, True, True, True)
        assert set(read_zip(tmp_path)) == {"metadata.json"}
        assert not any("data.lua" in c[1] for c in session.calls)


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


class TestDumpFingerprint:
    def test_metadata_ignored(self):
        a = make_zip({"a.json": "1", "metadata.json": "x"})
        b = make_zip({"a.json": "1", "metadata.json": "completely different"})
        assert gi.dump_fingerprint(a) == gi.dump_fingerprint(b)

    def test_content_differs(self):
        a = make_zip({"a.json": "1", "metadata.json": "x"})
        b = make_zip({"a.json": "2", "metadata.json": "x"})
        assert gi.dump_fingerprint(a) != gi.dump_fingerprint(b)

    def test_name_differs(self):
        a = make_zip({"a.json": "1"})
        b = make_zip({"b.json": "1"})
        assert gi.dump_fingerprint(a) != gi.dump_fingerprint(b)

    def test_boundary_unambiguous(self):
        a = make_zip({"a": "bc"})
        b = make_zip({"ab": "c"})
        assert gi.dump_fingerprint(a) != gi.dump_fingerprint(b)


class TestLatestDump:
    def test_picks_newest_by_name(self, tmp_path):
        for n in ("2026-01-01_000000", "2026-03-01_000000", "2026-02-01_000000"):
            (tmp_path / f"{n}_fritzbox-data.zip").write_bytes(b"")
        assert gi.latest_dump(tmp_path).name == "2026-03-01_000000_fritzbox-data.zip"

    def test_empty_dir(self, tmp_path):
        assert gi.latest_dump(tmp_path) is None

    def test_missing_dir(self, tmp_path):
        assert gi.latest_dump(tmp_path / "nope") is None

    def test_ignores_non_matching(self, tmp_path):
        (tmp_path / "2026-01-01_000000_other.zip").write_bytes(b"")
        (tmp_path / "zzz_notes.txt").write_text("x")
        assert gi.latest_dump(tmp_path) is None


class ChangingSession(FakeSession):
    """FakeSession whose eventlog content can be altered between runs."""

    suffix = ""

    def _answer(self, method, url, kwargs):
        resp = super()._answer(method, url, kwargs)
        if url.endswith("dino/eventlog") and resp.status_code == 200:
            return FakeResponse(json.dumps({"url": url, "v": self.suffix}))
        return resp


class TestRunUnchanged:
    @pytest.fixture(autouse=True)
    def distinct_names(self, monkeypatch):
        counter = itertools.count()
        monkeypatch.setattr(webapi_dump, "strftime", lambda fmt: f"2026-01-01_{next(counter):06d}")

    def _zips(self, path):
        return sorted(path.glob("*_fritzbox-data.zip"))

    def test_identical_written_once(self, tmp_path, setup_run, caplog):
        setup_run(FakeSession())
        with caplog.at_level("INFO"):
            gi.run("https://fb", "u", "p", tmp_path)
            gi.run("https://fb", "u", "p", tmp_path)
        assert len(self._zips(tmp_path)) == 1
        assert "unchanged" in caplog.text

    def test_changed_written_again(self, tmp_path, setup_run):
        session = ChangingSession()
        setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path)
        session.suffix = "new"
        gi.run("https://fb", "u", "p", tmp_path)
        assert len(self._zips(tmp_path)) == 2

    def test_always_write(self, tmp_path, setup_run):
        setup_run(FakeSession())
        gi.run("https://fb", "u", "p", tmp_path)
        gi.run("https://fb", "u", "p", tmp_path, always_write=True)
        assert len(self._zips(tmp_path)) == 2

    def test_corrupt_previous_written(self, tmp_path, setup_run):
        setup_run(FakeSession())
        (tmp_path / "2025-01-01_000000_fritzbox-data.zip").write_bytes(b"not a zip")
        assert gi.run("https://fb", "u", "p", tmp_path) == 0
        assert len(self._zips(tmp_path)) == 2


class TestTimeout:
    def test_get_session_id_uses_timeout(self):
        sess = FakeLoginSession([xml(sid=SID_OK)])
        gi.get_session_id("https://fb", "u", "p", session=sess, timeout=5.0)
        assert all(c[1]["timeout"] == 5.0 for c in sess.calls)

    def test_logout_uses_timeout(self):
        sess = FakeLoginSession([""])
        gi.logout("https://fb", SID_OK, session=sess, timeout=6.0)
        assert sess.calls[0][1]["timeout"] == 6.0

    def test_fetch_passes_timeout(self):
        sess = FakeSession()
        webapi_dump._fetch(sess, "GET", "https://fb/x", [], timeout=7.0)
        assert sess.calls[0][2]["timeout"] == 7.0

    def test_run_uses_timeout_everywhere(self, tmp_path, setup_run):
        session = FakeSession()
        setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path, timeout=9.0)
        assert session.calls
        assert all(c[2]["timeout"] == 9.0 for c in session.calls)

    def test_no_env_timeout_helper(self):
        assert not hasattr(gi, "get_http_timeout")


class TestSingleSession:
    def test_session_shared_for_login_and_logout(self, tmp_path, setup_run):
        session = FakeSession()
        logouts = setup_run(session)
        gi.run("https://fb", "u", "p", tmp_path)
        assert logouts[0][2] is session


class TestTlsCert:
    def test_explicit_overrides(self, tmp_path):
        assert gi.resolve_tls_cert(tmp_path / "x.pem") == tmp_path / "x.pem"

    def test_default_independent_of_cwd(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        cert = gi.resolve_tls_cert()
        assert cert.is_absolute()
        assert cert.name == "fritz_box_certificate.pem"
        assert cert.parent == settings_mod.PROJECT_ROOT

    def test_none_gives_default(self):
        assert gi.resolve_tls_cert(None) == gi.resolve_tls_cert()

    def test_relative_explicit_resolved_against_project_root(self, monkeypatch, tmp_path):
        cwd = tmp_path / "cwd"
        project = tmp_path / "project"
        cwd.mkdir()
        project.mkdir()
        monkeypatch.chdir(cwd)
        monkeypatch.setattr(settings_mod, "PROJECT_ROOT", project)
        assert gi.resolve_tls_cert(Path("./my.pem")) == project / "my.pem"

    def test_missing_cert_exits(self, tmp_path):
        with pytest.raises(SystemExit, match="certificate"):
            gi.check_tls_cert(tmp_path / "missing.pem")

    def test_existing_cert_ok(self, tmp_path):
        cert = tmp_path / "c.pem"
        cert.write_text("x")
        assert gi.check_tls_cert(cert) == cert


class TestMaskSecrets:
    def test_nested(self):
        data = {"a": {"WpaKey": "s", "ssid": "n"}, "l": [{"password": "p"}, {"x": 1}], "key1": "k", "pin": 1}
        out = gi.mask_secrets(data)
        assert out["a"] == {"WpaKey": "<HIDDEN>", "ssid": "n"}
        assert out["l"] == [{"password": "<HIDDEN>"}, {"x": 1}]
        assert out["key1"] == "<HIDDEN>"
        assert out["pin"] == "<HIDDEN>"

    @pytest.mark.parametrize("key", ["passphrase", "PassWord", "preshared_key", "mySecret", "psk", "key", "key12"])
    def test_keys_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "<HIDDEN>"}

    @pytest.mark.parametrize("key", ["PIN", "dect_pin", "PinCode", "pin2"])
    def test_pin_keys_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "<HIDDEN>"}

    @pytest.mark.parametrize("key", ["mapping", "spinner", "shipping", "ssid", "pinned_count"])
    def test_unrelated_keys_not_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "v"}

    @pytest.mark.parametrize(
        "key",
        [
            # keys observed unmasked in real FRITZ!OS 8.x dumps
            "passwd",
            "configexport_passwd",
            "pwd",
            "username",
            "xauth_username",
            "access_username",
            "accountname",
            "sid",
            "wg_device_config",
            "wg_master_config",
            "wg_slave_config",
            "wg_mastered_slave_config",
            "pskvalue",
            "guest_pskvalue",
            "vpn_psk",
            "wg_preshared_key",
            "PrivateKey",
            "auth_token",
        ],
    )
    def test_observed_secret_keys_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "<HIDDEN>"}

    @pytest.mark.parametrize("key", ["ssid", "guest_ssid", "user_UIDs", "boxuser_id", "sid_count", "wg_endpoint"])
    def test_similar_keys_not_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "v"}

    @pytest.mark.parametrize("key", ["keyboard", "name", "ssid"])
    def test_keys_not_masked(self, key):
        assert gi.mask_secrets({key: "v"}) == {key: "v"}

    def test_scalar_unchanged(self):
        assert gi.mask_secrets("abc") == "abc"

    @pytest.mark.parametrize("value", [True, False, None, ""])
    def test_non_secret_values_keep_type(self, value):
        """Flags / empty values carry no secret and must keep their meaning (e.g. "password set?")."""
        assert gi.mask_secrets({"pwdSet": value}) == {"pwdSet": value}


class TestMaskInRun:
    def _session(self):
        sess = FakeSession()
        orig = sess._answer

        def answer(method, url, kwargs):
            if url.endswith("dino/eventlog"):
                return FakeResponse(json.dumps({"password": "pw", "ok": 1}))
            if url.endswith("/api/v0/usb"):
                return FakeResponse("<html>password</html>")
            return orig(method, url, kwargs)

        sess._answer = answer
        return sess

    def test_masked_by_default(self, tmp_path, setup_run):
        setup_run(self._session())
        gi.run("https://fb", "u", "p", tmp_path)
        files = read_zip(tmp_path)
        assert json.loads(files["dino_eventlog.json"]) == {"password": "<HIDDEN>", "ok": 1}
        assert files["usb.json"] == "<html>password</html>"

    def test_no_mask(self, tmp_path, setup_run):
        setup_run(self._session())
        gi.run("https://fb", "u", "p", tmp_path, mask=False)
        assert json.loads(read_zip(tmp_path)["dino_eventlog.json"])["password"] == "pw"


class TestZipSingleOpen:
    def test_metadata_last_and_single_open(self, tmp_path, setup_run, monkeypatch):
        setup_run(FakeSession())
        opened = []
        orig = webapi_dump.zipfile.ZipFile
        monkeypatch.setattr(webapi_dump.zipfile, "ZipFile", lambda *a, **k: opened.append(a) or orig(*a, **k))
        gi.run("https://fb", "u", "p", tmp_path)
        assert len(opened) == 1
        zips = list(tmp_path.glob("*.zip"))
        with orig(zips[0]) as zf:
            assert zf.namelist()[-1] == "metadata.json"


class TestMetadataProgram:
    def test_program_name_and_version(self, tmp_path, setup_run):
        setup_run(FakeSession())
        gi.run("https://fb", "u", "p", tmp_path)
        program = json.loads(read_zip(tmp_path)["metadata.json"])["program"]
        assert program == {"name": "fbmon", "version": version("fritzboxmonitoring")}


class TestRemovedGlobals:
    def test_no_main_or_logging_globals(self):
        for name in ("main", "LOGGING_STREAM", "DEBUG", "__version__"):
            assert not hasattr(gi, name)


class TestTr064InZip:
    def test_includes_compact_tr064_json(self, tmp_path, setup_run, monkeypatch, make_settings):
        setup_run(FakeSession())
        seen = []
        sample = {"Hosts1": {"X_AVM-DE_GetMeshListPath": {"nodes": [1, 2]}}, "DeviceInfo1": {"GetInfo": {"v": "8.51"}}}
        monkeypatch.setattr(
            webapi_dump.tr064,
            "collect",
            lambda s, with_devicelog=False, mask=True: seen.append((s, with_devicelog, mask)) or sample,
        )
        settings = make_settings()
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=settings) == 0
        assert seen == [(settings, False, True)]
        files = read_zip(tmp_path)
        assert "tr064.json" in files
        assert ": " not in files["tr064.json"]
        assert ", " not in files["tr064.json"]
        assert json.loads(files["tr064.json"]) == sample
        assert json.loads(files["metadata.json"])["failed_endpoints"] == []
        (zip_path,) = tmp_path.glob("*.zip")
        with zipfile.ZipFile(zip_path) as zf:
            assert zf.namelist()[-1] == "metadata.json"

    def test_tr064_includes_devicelog_when_dino_eventlog_missing(self, tmp_path, setup_run, monkeypatch, make_settings):
        setup_run(FakeSession(fail=("dino/eventlog",)))
        seen = []
        monkeypatch.setattr(
            webapi_dump.tr064,
            "collect",
            lambda s, with_devicelog=False, mask=True: seen.append(with_devicelog) or {"DeviceInfo1": {"GetInfo": {}}},
        )
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=make_settings()) == 0
        assert seen == [True]

    def test_webapi_wrong_major_falls_back_to_tr064_zip(self, tmp_path, setup_run, monkeypatch, make_settings):
        logouts = setup_run(FakeSession(version="9.00"))
        seen = []
        sample = {
            "DeviceInfo1": {"GetInfo": {"NewSoftwareVersion": "154.09.00", "NewDeviceLog": "01.01.26 00:00:00 x"}}
        }
        monkeypatch.setattr(
            webapi_dump.tr064,
            "collect",
            lambda s, with_devicelog=False, mask=True: seen.append(with_devicelog) or sample,
        )
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=make_settings()) == 1
        assert seen == [True]
        assert len(logouts) == 1
        files = read_zip(tmp_path)
        assert set(files) == {"tr064.json", "metadata.json"}
        assert json.loads(files["tr064.json"]) == sample
        meta = json.loads(files["metadata.json"])
        assert meta["fritzbox"]["version"] == "9.00"
        assert len(meta["failed_endpoints"]) == 1
        assert meta["failed_endpoints"][0]["url"] == "https://fb"

    def test_webapi_login_error_falls_back_to_tr064_zip(self, tmp_path, monkeypatch, make_settings):
        monkeypatch.setattr(webapi_client, "Session", FakeSession)
        monkeypatch.setattr(
            webapi_dump,
            "get_session_id",
            lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("tls mismatch")),
        )
        sample = {"DeviceInfo1": {"GetInfo": {"NewSoftwareVersion": "154.09.00"}}}
        monkeypatch.setattr(webapi_dump.tr064, "collect", lambda s, with_devicelog=False, mask=True: sample)
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=make_settings()) == 1
        files = read_zip(tmp_path)
        assert set(files) == {"tr064.json", "metadata.json"}
        meta = json.loads(files["metadata.json"])
        assert meta["fritzbox"]["version"] == "154.09.00"
        assert "tls mismatch" in meta["failed_endpoints"][0]["error"]

    def test_tr064_failure_keeps_webapi_zip_and_returns_one(self, tmp_path, setup_run, monkeypatch, make_settings):
        setup_run(FakeSession())

        def boom(s, with_devicelog=False, mask=True):
            raise webapi_dump.FritzConnectionException("tr064 down")

        monkeypatch.setattr(webapi_dump.tr064, "collect", boom)
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=make_settings()) == 1
        files = read_zip(tmp_path)
        assert "generic.json" in files
        assert "tr064.json" not in files
        failed = json.loads(files["metadata.json"])["failed_endpoints"]
        assert any("tr064 down" in f["error"] for f in failed)

    def test_both_fail_writes_no_zip(self, tmp_path, setup_run, monkeypatch, make_settings):
        setup_run(FakeSession(version="9.00"))

        def boom(s, with_devicelog=False, mask=True):
            raise webapi_dump.FritzConnectionException("tr064 down")

        monkeypatch.setattr(webapi_dump.tr064, "collect", boom)
        assert gi.run("https://fb", "u", "p", tmp_path, tr064_settings=make_settings()) == 1
        assert list(tmp_path.glob("*.zip")) == []
