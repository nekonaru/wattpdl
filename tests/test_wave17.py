"""
v2.12.0 regression tests (wave 17: edge inputs and dry-run consistency):

- run_interactive() called without an args namespace used to crash on the
  unguarded pdf options; every other option was already guarded.
- --watch ignored --filename, and it still ran the writer library check on
  --dry-run (which writes nothing), unlike every other flow.
- resolve_save_dir() used to traceback when the default Downloads folder
  could not be created, and a dry run still created that folder.
- A metadata cache entry whose parts are not {id: ...} dicts is treated as a
  cache miss instead of crashing the download loop.
- Mode 4 output names tolerate a missing/non-string chapter title.
"""
import json
import pathlib
import time

import pytest

from wattpdl import app as app_mod
from wattpdl import cli as cli_mod
from wattpdl import cli_args, metacache
from wattpdl import config as config_mod
from wattpdl.flows import common as common_mod
from wattpdl.flows import single as single_mod


class TestInteractiveWithoutArgs:
    def test_run_interactive_accepts_no_args(self, monkeypatch, tmp_path):
        from wattpdl import metacache as meta_mod

        monkeypatch.setattr(meta_mod, "CACHE_DIR", tmp_path / "cache")
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(app_mod.cli, "get_default_download_dir", lambda create=True: tmp_path)
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda story_id, timeout=None: ("Judul", "Penulis", [{"id": 1, "title": "Ch1"}], {}))
        answers = iter(["11", "1", "1", ""])
        monkeypatch.setattr(app_mod.cli.Prompt, "ask", lambda *a, **kw: next(answers))
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        calls = []
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: calls.append((a, kw)))

        app_mod.run_interactive()

        assert len(calls) == 1
        assert calls[0][1]["pdf_pagesize"] is None
        assert calls[0][1]["pdf_font_size"] is None


class TestWatchFlags:
    def _run_watch(self, monkeypatch, argv):
        captured = {}
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda sid, timeout=None: ("T", "A", [{"id": 1, "title": "C"}], {}))
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: captured.update(kw) or True)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: pathlib.Path("."))
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(single_mod, "fetch_cover", lambda *a, **kw: None)
        monkeypatch.setattr(single_mod.time, "sleep", lambda seconds: None)
        library_calls = []
        monkeypatch.setattr(single_mod.writers, "check_format_libraries",
                            lambda code, console: library_calls.append(code))
        app_mod.run_watch(cli_args.parse_args(argv))
        return captured, library_calls

    def _argv(self, *extra):
        return ["--id", "1", "--mode", "1", "--watch",
                "--watch-interval", "1", "--watch-max-iterations", "1", *extra]

    def test_filename_is_forwarded(self, monkeypatch):
        captured, _ = self._run_watch(monkeypatch, self._argv("--filename", "MyBook"))
        assert captured.get("filename") == "MyBook"

    def test_dry_run_skips_writer_library_check(self, monkeypatch):
        captured, library_calls = self._run_watch(monkeypatch, self._argv("--dry-run"))
        assert captured.get("dry_run") is True
        assert library_calls == []

    def test_library_check_runs_without_dry_run(self, monkeypatch):
        _, library_calls = self._run_watch(monkeypatch, self._argv())
        assert library_calls == ["1"]


class TestResolveSaveDir:
    def test_unwritable_default_dir_exits_cleanly(self, monkeypatch):
        def fail_default(create=True):
            raise OSError("home is read-only")

        monkeypatch.setattr(common_mod.cli, "get_default_download_dir", fail_default)
        with pytest.raises(SystemExit):
            common_mod.resolve_save_dir("", {})

    def test_dry_run_does_not_create_default_dir(self, monkeypatch, tmp_path):
        target = tmp_path / "Downloads"

        def fake_default(create=True):
            if create:
                target.mkdir(parents=True)
            return target

        monkeypatch.setattr(common_mod.cli, "get_default_download_dir", fake_default)
        resolved = common_mod.resolve_save_dir("", {}, create_dirs=False)
        assert resolved == target
        assert not target.exists()


class TestDefaultDownloadDir:
    def test_create_flag(self, monkeypatch, tmp_path):
        monkeypatch.delenv("XDG_DOWNLOAD_DIR", raising=False)
        monkeypatch.setattr(cli_mod.pathlib.Path, "home", classmethod(lambda cls: tmp_path))
        assert cli_mod.get_default_download_dir(create=False) == tmp_path / "Downloads"
        assert not (tmp_path / "Downloads").exists()
        assert cli_mod.get_default_download_dir() == tmp_path / "Downloads"
        assert (tmp_path / "Downloads").is_dir()


class TestMetacachePartValidation:
    def test_part_without_id_is_a_cache_miss(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        payload = {"cached_at": time.time(), "title": "T", "author": "A",
                   "parts": [{"title": "no id"}, "garbage"], "meta": {}}
        (tmp_path / "7.json").write_text(json.dumps(payload), encoding="utf-8")
        assert metacache.get_cached_story("7") is None

    def test_valid_parts_are_still_cached(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        payload = {"cached_at": time.time(), "title": "T", "author": "A",
                   "parts": [{"id": 1, "title": "C"}], "meta": {}}
        (tmp_path / "8.json").write_text(json.dumps(payload), encoding="utf-8")
        assert metacache.get_cached_story("8")[2] == [{"id": 1, "title": "C"}]


class TestMode4OutputName:
    def test_null_title_falls_back(self, tmp_path):
        path = common_mod._output_path(tmp_path, "Base", "4", "1", [(3, {"id": 9, "title": None})])
        assert path.name == "Base_Ch003_Chapter_3.txt"

    def test_non_dict_part_falls_back(self, tmp_path):
        path = common_mod._output_path(tmp_path, "Base", "4", "1", [(2, "junk")])
        assert path.name == "Base_Ch002_Chapter_2.txt"
