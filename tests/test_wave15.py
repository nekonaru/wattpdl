"""
v2.11.0 regression tests (diagnostics and link parsing):

- --doctor treats a 404 from the probe story as "API reachable" instead of
  reporting a network failure (the probe story can be deleted some day).
- extract_story_id accepts Wattpad URLs regardless of case (uppercase
  scheme/domain or "/Story/"), and the per-chapter link hint is still given
  for uppercase mobile links.
"""
import pytest
import requests

from wattpdl import api, metacache
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows import tooling


class _Resp404:
    status_code = 404

    def raise_for_status(self):
        resp = requests.Response()
        resp.status_code = 404
        err = requests.HTTPError("404 Client Error")
        err.response = resp
        raise err

    def json(self):
        return {"detail": "Not found."}


class TestDoctorDeletedProbeStory:
    def test_404_counts_as_reachable(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path / "cache")
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path / "progress")
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")

        class Session:
            def get(self, url, timeout=None, **kw):
                return _Resp404()

        monkeypatch.setattr(api, "_http_session", lambda: Session())
        rows = tooling.doctor_checks()
        api_rows = [row for row in rows
                    if row[0] == tooling.t("doctor.api", host=tooling.t("doctor.host_main"))]
        assert api_rows and api_rows[0][1] is True
        assert "404" in api_rows[0][2]
        # No misleading network hint when the hosts answered.
        assert not any(row[0] == tooling.t("doctor.api_hint") for row in rows)


class TestStoryIdCaseInsensitive:
    def test_uppercase_story_url(self):
        assert api.extract_story_id("HTTPS://WWW.WATTPAD.COM/STORY/123-title") == "123"

    def test_mixed_case_story_path(self):
        assert api.extract_story_id("https://www.wattpad.com/Story/456-x") == "456"

    def test_uppercase_chapter_link_gets_the_specific_hint(self):
        with pytest.raises(ValueError) as exc:
            api.extract_story_id("https://WWW.WATTPAD.COM/1234567-Title-Part")
        assert "story/" in str(exc.value)

    def test_lowercase_still_works(self):
        assert api.extract_story_id("https://www.wattpad.com/story/789-a") == "789"
        assert api.extract_story_id(" 42 ") == "42"
