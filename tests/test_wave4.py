"""
v2.0.4 regression tests: --proxy wiring and the per-host doctor check.
"""
import pytest

from wattpdl import api, cli_args


class TestProxy:
    @pytest.fixture(autouse=True)
    def reset(self):
        api.set_proxy(None)
        api._thread_local.session = None
        yield
        api.set_proxy(None)
        api._thread_local.session = None

    def test_proxy_applied_to_new_session(self):
        api.set_proxy("http://127.0.0.1:8080")
        session = api._http_session()
        assert session.proxies.get("https") == "http://127.0.0.1:8080"
        assert session.proxies.get("http") == "http://127.0.0.1:8080"

    def test_no_proxy_by_default(self):
        api.set_proxy(None)
        session = api._http_session()
        assert session.proxies == {}

    def test_cli_rejects_invalid_proxy(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--proxy", "localhost:8080"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_cli_accepts_http_proxy(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--proxy", "http://127.0.0.1:8080"])
        cli_args.validate_common_args(args)


class TestDoctorPerHost:
    def test_doctor_checks_both_hosts(self, monkeypatch):
        from wattpdl import app as app_mod
        from wattpdl.flows import tooling

        calls = []

        class Resp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"parts": [{"id": 1}]}

        class FakeSession:
            def get(self, url, timeout=None, **kw):
                calls.append(url)
                return Resp()

        monkeypatch.setattr(tooling.api, "_http_session", lambda: FakeSession())
        rows = app_mod.doctor_checks()
        assert any(api.API_HOST in url for url in calls)
        assert any(api.API_FALLBACK_HOST in url for url in calls)
        api_rows = [row for row in rows if "chapters" in str(row[2])]
        assert api_rows and all(row[1] for row in api_rows)

    def test_doctor_hint_when_both_hosts_fail(self, monkeypatch):
        from wattpdl import app as app_mod
        from wattpdl.flows import tooling

        class FakeSession:
            def get(self, url, timeout=None, **kw):
                raise ConnectionError("reset")

        monkeypatch.setattr(tooling.api, "_http_session", lambda: FakeSession())
        rows = app_mod.doctor_checks()
        assert any(row[0] == tooling.t("doctor.api_hint") for row in rows)
