"""
v2.12.0 regression tests (watch flag integration and BOM-tolerant state):

- --watch --dry-run used to ignore --dry-run and really download; the flag is
  now forwarded and the cover is not fetched on a dry run.
- --watch --skip-existing is rejected instead of silently ignored.
- Local state files (library, config, update cache, progress journal) are read
  with utf-8-sig, so a BOM added by an editor no longer makes them silently
  empty.
"""
import json
import pathlib

import pytest

from wattpdl import api, cli_args, metacache, updater
from wattpdl import app as app_mod
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows import single as single_mod


class TestWatchFlagIntegration:
    def _run_watch(self, monkeypatch, argv):
        captured = {}
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda sid, timeout=None: ("T", "A", [{"id": 1, "title": "C"}], {}))
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: captured.update(kw) or True)
        monkeypatch.setattr(app_mod, "resolve_save_dir",
                            lambda *a, **kw: captured.update({"save_dir_kw": kw}) or pathlib.Path("."))
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(single_mod, "fetch_cover",
                            lambda *a, **kw: captured.update({"cover_fetched": True}) or None)
        monkeypatch.setattr(single_mod.time, "sleep", lambda seconds: None)
        app_mod.run_watch(cli_args.parse_args(argv))
        return captured

    def test_dry_run_is_forwarded_and_cover_skipped(self, monkeypatch):
        captured = self._run_watch(monkeypatch, ["--id", "1", "--mode", "1", "--watch",
                                                 "--watch-interval", "1", "--watch-max-iterations", "1",
                                                 "--dry-run"])
        assert captured.get("dry_run") is True
        assert "cover_fetched" not in captured
        assert captured.get("save_dir_kw", {}).get("create_dirs") is False

    def test_cover_fetched_without_dry_run(self, monkeypatch):
        captured = self._run_watch(monkeypatch, ["--id", "1", "--mode", "1", "--watch",
                                                 "--watch-interval", "1", "--watch-max-iterations", "1"])
        assert "dry_run" not in captured or captured.get("dry_run") is False
        assert captured.get("cover_fetched") is True
        assert captured.get("save_dir_kw", {}).get("create_dirs") is not False

    def test_skip_existing_with_watch_rejected(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--watch", "--skip-existing"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)


class TestBomTolerantState:
    def test_library_with_bom(self, tmp_path, monkeypatch):
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        (tmp_path / "library.json").write_bytes(
            b"\xef\xbb\xbf" + json.dumps({"1": {"title": "T", "num_parts": 2}}).encode())
        assert lib_mod.load_library() == {"1": {"title": "T", "num_parts": 2}}

    def test_config_with_bom(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        (tmp_path / "config.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"file_format": "3"}).encode())
        assert config_mod.load_config()["file_format"] == "3"

    def test_update_cache_with_bom(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater, "CACHE_FILE", tmp_path / "uc.json")
        (tmp_path / "uc.json").write_bytes(
            b"\xef\xbb\xbf" + json.dumps({"checked_at": 1, "latest_version": "9.9.9"}).encode())
        assert updater._load_cache()["latest_version"] == "9.9.9"

    def test_progress_journal_with_bom(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        line = json.dumps({"id": "p1", "title": "T", "text": "x"}) + "\n"
        (tmp_path / "5.jsonl").write_bytes(b"\xef\xbb\xbf" + line.encode())
        assert progress_mod.load_progress("5")["p1"]["text"] == "x"

    def test_metacache_with_bom(self, tmp_path, monkeypatch):
        import time

        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        payload = {"cached_at": time.time(), "title": "T", "author": "A", "parts": [], "meta": {}}
        (tmp_path / "42.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(payload).encode())
        assert metacache.get_cached_story("42") == ("T", "A", [], {})
