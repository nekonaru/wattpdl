"""
v2.12.0 regression tests (wave 21: malformed ids and uncreatable folders):

- extract_story_id(None)/non-string raised AttributeError instead of the
  usual "unrecognized" ValueError every caller handles.
- save_story_cache with unserializable parts (e.g. a set) raised TypeError
  from json.dumps, although the cache is documented as best-effort.
- save_chapter_progress with an unserializable text raised TypeError
  instead of being silently skipped like a full disk.
- --watch-max-iterations/--watch-interval were validated even without
  --watch, so an unused flag could fail an unrelated command.
- An --output-dir (or saved dir) that exists as a regular file crashed
  mkdir with FileExistsError instead of falling back to Downloads.
"""
import json
import pathlib
import time

import pytest

from wattpdl import api, cli_args, metacache
from wattpdl import progress as progress_mod
from wattpdl.flows import common as common_mod


class TestExtractStoryId:
    def test_none_and_non_string_are_unrecognized(self):
        for bad in (None, 123, ["1"]):
            with pytest.raises(ValueError):
                api.extract_story_id(bad)

    def test_valid_inputs_still_work(self):
        assert api.extract_story_id("123") == "123"
        assert api.extract_story_id("https://www.wattpad.com/story/123-t") == "123"


class TestBestEffortStateWrites:
    def test_metacache_save_unserializable_is_skipped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        metacache.save_story_cache("1", "T", "A", [{"id": {1, 2}}], {})
        assert metacache.get_cached_story("1") is None

    def test_progress_save_unserializable_is_skipped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        progress_mod.save_chapter_progress("9", 1, "T", {"not": "text"})
        assert progress_mod.load_progress("9") == {}


class TestUnusedWatchFlags:
    def test_watch_limits_ignored_without_watch(self):
        args = cli_args.parse_args(["--history", "--watch-max-iterations", "0",
                                    "--watch-interval", "0"])
        cli_args.validate_common_args(args)

    def test_watch_limits_validated_with_watch(self):
        args = cli_args.parse_args(["--id", "1", "--watch", "--watch-max-iterations", "0"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)
        args = cli_args.parse_args(["--id", "1", "--watch", "--watch-interval", "0"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)


class TestSaveDirIsAFile:
    def test_file_path_falls_back_to_default(self, monkeypatch, tmp_path):
        target_file = tmp_path / "afile"
        target_file.write_text("x", encoding="utf-8")
        default = tmp_path / "Downloads"
        monkeypatch.setattr(common_mod.cli, "get_default_download_dir",
                            lambda create=True: default)
        resolved = common_mod.resolve_save_dir(str(target_file), {})
        assert resolved == default

    def test_configured_file_path_falls_back(self, monkeypatch, tmp_path):
        target_file = tmp_path / "afile"
        target_file.write_text("x", encoding="utf-8")
        default = tmp_path / "Downloads"
        monkeypatch.setattr(common_mod.cli, "get_default_download_dir",
                            lambda create=True: default)
        resolved = common_mod.resolve_save_dir("", {"save_dir": str(target_file)})
        assert resolved == default
