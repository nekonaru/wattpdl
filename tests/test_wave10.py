"""
v2.6.0 regression tests (network safety and interruption):

- download_image follows redirects manually and re-checks every hop, so a
  public image URL cannot redirect into a private address (cloud metadata,
  localhost). Previously requests followed the redirect automatically after
  the single check of the original host.
- A failed --report write exits with a clean message instead of a traceback.
- Ctrl+C during a download exits quietly (code 130) instead of printing a
  Python traceback; finished chapters are already in the resume journal.
"""
import sys

import pytest
import responses as responses_lib

from wattpdl import api
from wattpdl import app as app_mod
from wattpdl import library as lib_mod


class TestImageRedirectSafety:
    @responses_lib.activate
    def test_redirect_to_private_host_is_blocked(self):
        responses_lib.add(
            responses_lib.GET, "https://images.example.com/a.jpg",
            status=302, headers={"Location": "http://169.254.169.254/latest/meta-data"},
        )
        responses_lib.add(
            responses_lib.GET, "http://169.254.169.254/latest/meta-data",
            body=b"SECRET", status=200,
        )
        assert api.download_image("https://images.example.com/a.jpg") is None
        # The private URL must never have been requested.
        assert [c.request.url for c in responses_lib.calls] == ["https://images.example.com/a.jpg"]

    @responses_lib.activate
    def test_relative_redirect_to_public_host_is_followed(self):
        responses_lib.add(
            responses_lib.GET, "https://images.example.com/a.jpg",
            status=302, headers={"Location": "/cdn/b.jpg"},
        )
        responses_lib.add(
            responses_lib.GET, "https://images.example.com/cdn/b.jpg",
            body=b"IMAGE-BYTES", status=200,
        )
        assert api.download_image("https://images.example.com/a.jpg") == b"IMAGE-BYTES"

    @responses_lib.activate
    def test_redirect_chain_too_long_returns_none(self):
        for i in range(api.MAX_IMAGE_REDIRECTS + 2):
            responses_lib.add(
                responses_lib.GET, f"https://images.example.com/{i}.jpg",
                status=302, headers={"Location": f"/{i + 1}.jpg"},
            )
        assert api.download_image("https://images.example.com/0.jpg") is None
        assert len(responses_lib.calls) == api.MAX_IMAGE_REDIRECTS + 1

    @responses_lib.activate
    def test_redirect_to_non_http_scheme_is_blocked(self):
        responses_lib.add(
            responses_lib.GET, "https://images.example.com/a.jpg",
            status=302, headers={"Location": "file:///etc/passwd"},
        )
        assert api.download_image("https://images.example.com/a.jpg") is None

    @responses_lib.activate
    def test_plain_download_still_works(self):
        responses_lib.add(
            responses_lib.GET, "https://images.example.com/a.jpg",
            body=b"PLAIN", status=200,
        )
        assert api.download_image("https://images.example.com/a.jpg") == b"PLAIN"


class TestReportWriteFailure:
    def test_unwritable_report_exits_cleanly(self, monkeypatch, tmp_path):
        blocker = tmp_path / "afile"
        blocker.write_text("x", encoding="utf-8")
        target = blocker / "sub" / "report.json"  # parent is a file, mkdir must fail
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--library", "--report", str(target),
                                          "--no-update-check"])
        with pytest.raises(SystemExit) as exc:
            app_mod.main()
        assert exc.value.code == 1

    def test_writable_report_still_written(self, monkeypatch, tmp_path):
        target = tmp_path / "r.json"
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--library", "--report", str(target),
                                          "--no-update-check"])
        app_mod.main()
        assert target.exists()


class TestKeyboardInterrupt:
    def test_ctrl_c_during_download_exits_130(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--id", "1", "--mode", "1", "--no-update-check"])

        def interrupted(args):
            raise KeyboardInterrupt()

        monkeypatch.setattr(app_mod, "run_non_interactive", interrupted)
        with pytest.raises(SystemExit) as exc:
            app_mod.main()
        assert exc.value.code == 130

    def test_ctrl_c_skips_report_writing(self, monkeypatch, tmp_path):
        written = []
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--id", "1", "--mode", "1",
                                          "--report", str(tmp_path / "r.json"), "--no-update-check"])
        monkeypatch.setattr(app_mod, "run_non_interactive",
                            lambda args: (_ for _ in ()).throw(KeyboardInterrupt()))
        monkeypatch.setattr(app_mod, "write_report", lambda *a, **kw: written.append(1))
        with pytest.raises(SystemExit):
            app_mod.main()
        assert written == []
