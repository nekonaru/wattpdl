"""
v2.12.0 regression tests (wave 19: corrupt state, bad image URLs, flag semantics):

- download_image promised to never raise, but a non-string URL or a malformed
  one from chapter HTML (bad IPv6 literal) raised AttributeError/ValueError
  and failed the whole chapter.
- Hand-edited library/history entries with wrongly typed fields crashed the
  rich tables and the --check-updates comparison.
- A non-string cached latest_version crashed the update check, which
  promises to never raise.
- A chapter part without an id aborted the whole download instead of
  failing just that chapter.
- --skip-existing was ignored in interactive mode (the overwrite prompt won).
- Batch flows (--user/--search/--file) still saved remembered preferences
  on --dry-run, when the other flows write nothing.
- --update-library --skip-existing silently did nothing; now rejected.
"""
import json
import time

import pytest

from wattpdl import api, cli_args, library, updater
from wattpdl import app as app_mod
from wattpdl import cli as cli_mod
from wattpdl import config as config_mod
from wattpdl.flows import batch as batch_mod


class TestDownloadImageNeverRaises:
    def test_non_string_url_returns_none(self):
        assert api.download_image(123) is None
        assert api.download_image(None) is None

    def test_malformed_url_returns_none(self):
        assert api.download_image("http://[invalid") is None

    def test_bad_image_url_does_not_fail_the_chapter(self, monkeypatch):
        monkeypatch.setattr(app_mod.api, "get_chapter_html",
                            lambda *a, **kw: '<img src="http://[invalid">hello')
        results, failed, _ = cli_mod.download_chapters(
            [(1, {"id": 1, "title": "C"})], story_id=None,
            include_images=True, retries=1, timeout=1)
        assert failed == []
        assert results == [(1, "C", "hello")]


class TestStateNormalization:
    def test_library_wrong_types_normalized(self, tmp_path, monkeypatch):
        monkeypatch.setattr(library, "LIBRARY_FILE", tmp_path / "library.json")
        data = {"1": {"title": "T", "num_parts": 2},
                "2": {"title": 123, "num_parts": "12"},
                "3": "junk", "4": {"other": 1}}
        (tmp_path / "library.json").write_text(json.dumps(data), encoding="utf-8")
        assert library.load_library() == {
            "1": {"title": "T", "num_parts": 2},
            "2": {"title": "2", "num_parts": 0},
            "4": {"other": 1},
        }

    def test_history_wrong_types_normalized(self, tmp_path, monkeypatch):
        monkeypatch.setattr(library, "HISTORY_FILE", tmp_path / "history.json")
        data = [{"story_id": 5, "title": None, "formats": ["txt", 7],
                 "chapters": "3", "at": 9}, "junk", {"title": "ok"}]
        (tmp_path / "history.json").write_text(json.dumps(data), encoding="utf-8")
        assert library.load_history() == [
            {"story_id": "5", "title": "?", "formats": ["txt"], "chapters": 0, "at": ""},
            {"title": "ok"},
        ]


class TestUpdateCheckRobustness:
    def test_parse_version_coerces_non_string(self):
        assert updater._parse_version(123) == (123,)
        assert updater._parse_version(None) == (0,)

    def test_non_string_cached_version_is_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater, "CACHE_FILE", tmp_path / "uc.json")
        (tmp_path / "uc.json").write_text(
            json.dumps({"checked_at": time.time(), "latest_version": 999}), encoding="utf-8")
        assert updater.check_for_update() is None


class TestMissingPartId:
    def test_missing_id_fails_one_chapter_only(self, monkeypatch):
        monkeypatch.setattr(app_mod.api, "get_chapter_html", lambda *a, **kw: "text")
        results, failed, _ = cli_mod.download_chapters(
            [(1, {"title": "no id"}), (2, {"id": 2, "title": "ok"})],
            story_id=None, retries=1, timeout=1)
        assert len(results) == 2
        assert results[1] == (2, "ok", "text")
        assert failed == ["Chapter 1: no id"]


class TestSkipExistingSemantics:
    def test_interactive_skip_existing_skips_without_prompt(self, monkeypatch, tmp_path):
        target = tmp_path / "Story.txt"
        target.write_text("old", encoding="utf-8")

        def no_prompt(*a, **kw):
            raise AssertionError("overwrite prompt must not be shown")

        monkeypatch.setattr(app_mod.cli.Confirm, "ask", no_prompt)
        completed = app_mod.run_download(
            "1", "Story", "A", [{"id": 1, "title": "C"}], "1", "1", tmp_path,
            interactive=True, skip_existing=True, formats=["1"], timeout=5)
        assert completed is True
        assert target.read_text(encoding="utf-8") == "old"

    def test_interactive_flow_forwards_skip_existing(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(app_mod.cli, "get_default_download_dir", lambda create=True: tmp_path)
        monkeypatch.setattr(app_mod, "fetch_story_or_exit",
                            lambda sid, use_cache=True, timeout=None, require_parts=True:
                            ("Judul", "Penulis", [{"id": 1, "title": "Ch1"}], {}))
        answers = iter(["11", "1", "1", ""])
        monkeypatch.setattr(app_mod.cli.Prompt, "ask", lambda *a, **kw: next(answers))
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        calls = []
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: calls.append((a, kw)))

        app_mod.run_interactive(cli_args.parse_args(["--skip-existing"]))

        assert calls[0][1]["skip_existing"] is True

    def test_update_library_skip_existing_rejected(self):
        args = cli_args.parse_args(["--update-library", "--skip-existing"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)


class TestBatchDryRunWritesNothing:
    def _run_file_mode(self, monkeypatch, tmp_path, extra):
        ids = tmp_path / "ids.txt"
        ids.write_text("1\n", encoding="utf-8")
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(app_mod, "_fetch_story_tolerant",
                            lambda sid, timeout=None: (("T", "A", [{"id": 1, "title": "C"}], {}), None))
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: True)
        saved = []
        monkeypatch.setattr(batch_mod, "save_preferences", lambda **kw: saved.append(kw))
        args = cli_args.parse_args(
            ["--file", str(ids), "--output-dir", str(tmp_path), *extra])
        app_mod.run_file_mode(args)
        return saved

    def test_dry_run_does_not_save_preferences(self, monkeypatch, tmp_path):
        assert self._run_file_mode(monkeypatch, tmp_path, ["--dry-run"]) == []

    def test_real_run_saves_preferences(self, monkeypatch, tmp_path):
        saved = self._run_file_mode(monkeypatch, tmp_path, [])
        assert len(saved) == 1
