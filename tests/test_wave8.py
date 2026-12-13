"""
v2.4.0 regression tests (batch/watch resilience and consistency):

- Story-info and author-stories requests retry and fall back to the mirror
  API host, like search already did (a network resetting www may still
  reach api.wattpad.com). A 404 still fails immediately on the main host.
- --watch retries an incomplete cycle on the next check instead of sitting
  on the partial file forever.
- --search uses the tolerant fetch: one failed story no longer aborts the
  rest of the selection, and partial downloads count as failed in batch
  summaries (--user/--file/--search/--update-library).
- Repeated IDs in a --file list are downloaded once.
- Separate EPUB chapter books carry the same metadata as the info book.
- Local state files (config/library/history/caches) are written atomically.
- run_download reports success/failure to its callers.
"""
import io
import json
import zipfile

import pytest
import requests

from wattpdl import api, cli_args, writers
from wattpdl import app as app_mod
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows import batch as batch_mod
from wattpdl.flows import single as single_mod


class _Resp:
    def __init__(self, payload=None, status=200):
        self._payload = payload or {}
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            resp = requests.Response()
            resp.status_code = self.status_code
            err = requests.HTTPError(f"{self.status_code} error")
            err.response = resp
            raise err

    def json(self):
        return self._payload


class TestMirrorFallbackForInfoEndpoints:
    STORY = {"id": 1, "title": "T", "user": {"name": "A"},
             "parts": [{"id": 1, "title": "C"}], "tags": []}

    def test_story_info_falls_back_to_mirror(self, monkeypatch):
        monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
        urls = []

        class Session:
            def get(self, url, params=None, timeout=None, **kw):
                urls.append(url)
                if url.startswith(api.API_HOST):
                    raise requests.ConnectionError("reset by peer")
                return _Resp(self_payload())

        def self_payload():
            return TestMirrorFallbackForInfoEndpoints.STORY

        monkeypatch.setattr(api, "_http_session", lambda: Session())
        title, _author, parts, _meta = api.get_story_info("1")
        assert title == "T" and len(parts) == 1
        assert any(u.startswith(api.API_FALLBACK_HOST) for u in urls)

    def test_story_info_404_never_touches_mirror(self, monkeypatch):
        monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
        urls = []

        class Session:
            def get(self, url, params=None, timeout=None, **kw):
                urls.append(url)
                return _Resp(status=404)

        monkeypatch.setattr(api, "_http_session", lambda: Session())
        with pytest.raises(api.StoryNotFoundError):
            api.get_story_info("404")
        assert len(urls) == 1 and urls[0].startswith(api.API_HOST)

    def test_author_stories_falls_back_to_mirror(self, monkeypatch):
        monkeypatch.setattr(api.time, "sleep", lambda seconds: None)

        class Session:
            def get(self, url, params=None, timeout=None, **kw):
                if url.startswith(api.API_HOST):
                    raise requests.ConnectionError("reset by peer")
                return _Resp({"stories": [{"id": 7, "title": "S", "numParts": 3, "completed": True}]})

        monkeypatch.setattr(api, "_http_session", lambda: Session())
        stories = api.get_author_stories("bob")
        assert stories == [{"id": "7", "title": "S", "num_parts": 3, "completed": True}]


class TestWatchRetriesIncomplete:
    def _run_watch(self, monkeypatch, results):
        calls = []
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda story_id, timeout=None: ("T", "A", [{"id": 1, "title": "C"}], {}))

        def fake_download(*a, **kw):
            calls.append(1)
            return results[len(calls) - 1]

        monkeypatch.setattr(app_mod, "run_download", fake_download)
        monkeypatch.setattr(single_mod, "fetch_cover", lambda *a, **kw: None)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: None)
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(single_mod.time, "sleep", lambda seconds: None)
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--watch",
                                    "--watch-interval", "1", "--watch-max-iterations", "2"])
        app_mod.run_watch(args)
        return calls

    def test_partial_cycle_is_retried_next_check(self, monkeypatch):
        assert len(self._run_watch(monkeypatch, [False, True])) == 2

    def test_complete_cycle_is_not_redownloaded(self, monkeypatch):
        assert len(self._run_watch(monkeypatch, [True, True])) == 1


class TestSearchBatchTolerance:
    def _setup(self, monkeypatch, tmp_path, fetch_map, download_result=True):
        monkeypatch.setattr(app_mod.api, "search_stories", lambda *a, **kw: [
            {"id": "gone", "title": "Gone", "num_parts": 1, "completed": False, "author": "x"},
            {"id": "ok", "title": "OK", "num_parts": 1, "completed": False, "author": "y"},
        ])
        monkeypatch.setattr(app_mod, "_fetch_story_tolerant",
                            lambda sid, timeout=None: fetch_map[sid])
        calls = []
        monkeypatch.setattr(app_mod, "run_download",
                            lambda *a, **kw: calls.append(a[0]) or download_result)
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": str(tmp_path), "ui_lang": None})
        monkeypatch.setattr(config_mod, "save_config", lambda **kw: None)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        return calls

    def test_failed_fetch_skips_story_and_continues(self, monkeypatch, tmp_path):
        info = ("OK", "Y", [{"id": 1, "title": "C"}], {})
        calls = self._setup(monkeypatch, tmp_path, {"gone": (None, "boom"), "ok": (info, None)})
        args = cli_args.parse_args(["--search", "x", "--select", "all", "--dry-run"])
        app_mod.run_search(args)
        assert calls == ["ok"]

    def test_partial_download_counts_as_failed(self, monkeypatch, tmp_path, capsys):
        info = ("OK", "Y", [{"id": 1, "title": "C"}], {})
        self._setup(monkeypatch, tmp_path, {"gone": (info, None), "ok": (info, None)},
                    download_result=False)
        args = cli_args.parse_args(["--search", "x", "--select", "all", "--dry-run"])
        app_mod.run_search(args)
        assert "2 failed" in capsys.readouterr().out


class TestFileModeDedupeAndCounting:
    def test_duplicate_ids_downloaded_once_and_partial_counts_failed(self, monkeypatch, tmp_path, capsys):
        list_file = tmp_path / "ids.txt"
        list_file.write_text("11\nhttps://www.wattpad.com/story/11-x\n22\n", encoding="utf-8")

        def fetch(sid, timeout=None):
            return (f"T{sid}", "A", [{"id": 1, "title": "C"}], {}), None

        monkeypatch.setattr(app_mod, "_fetch_story_tolerant", fetch)
        calls = []
        monkeypatch.setattr(app_mod, "run_download",
                            lambda *a, **kw: calls.append(a[0]) or (a[0] == "22"))
        monkeypatch.setattr(batch_mod, "fetch_cover", lambda *a, **kw: None)
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": str(tmp_path), "ui_lang": None})
        monkeypatch.setattr(config_mod, "save_config", lambda **kw: None)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        args = cli_args.parse_args(["--file", str(list_file), "--mode", "1", "--dry-run"])
        app_mod.run_file_mode(args)
        assert calls == ["11", "22"]
        assert "1 failed" in capsys.readouterr().out

    def test_update_library_partial_not_counted_as_updated(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        lib_mod.remember_story("55", "Story", 1)
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda sid, timeout=None: ("Story", "A",
                                                        [{"id": 1, "title": "C"}, {"id": 2, "title": "C2"}], {}))
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: False)
        monkeypatch.setattr(batch_mod, "fetch_cover", lambda *a, **kw: None)
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": str(tmp_path), "ui_lang": None})
        monkeypatch.setattr(config_mod, "save_config", lambda **kw: None)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        args = cli_args.parse_args(["--update-library", "--mode", "1"])
        app_mod.run_update_library(args)
        assert "0 stories updated" in capsys.readouterr().out


class TestSeparateEpubMeta:
    def test_chapter_epub_carries_story_metadata(self, tmp_path):
        out = tmp_path / "sep.zip"
        meta = {"tags": ["Fantasy", "Romance"], "description": "Desc here", "completed": True}
        writers.write_separate_epub_zip(out, "Judul", "Penulis", "99",
                                        [(1, "Chap 1", "Isi")], meta=meta)
        with zipfile.ZipFile(out) as zf:
            name = [n for n in zf.namelist() if n.endswith(".epub") and not n.startswith("000")][0]
            inner = zipfile.ZipFile(io.BytesIO(zf.read(name)))
            opf = inner.read("EPUB/content.opf").decode("utf-8")
        assert "Fantasy" in opf and "Desc here" in opf and "Completed" in opf


class TestAtomicStateWrites:
    def test_config_roundtrip_and_no_temp_leftovers(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "sub" / "config.json")
        config_mod.save_config(save_dir=str(tmp_path), file_format="3")
        assert config_mod.load_config()["file_format"] == "3"
        assert [p.name for p in (tmp_path / "sub").iterdir()] == ["config.json"]

    def test_failed_replace_keeps_previous_content(self, tmp_path, monkeypatch):
        from wattpdl import stateio

        target = tmp_path / "state.json"
        target.write_text("old", encoding="utf-8")
        monkeypatch.setattr(stateio.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
        with pytest.raises(OSError):
            stateio.write_text_atomic(target, "new")
        assert target.read_text(encoding="utf-8") == "old"
        assert [p.name for p in tmp_path.iterdir()] == ["state.json"]


class TestChapterSelectionModeValidation:
    def test_chapters_with_mode_2_rejected(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "2", "--chapters", "1"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_chapter_with_mode_1_rejected(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--chapter", "1"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_chapters_with_mode_3_accepted(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "3", "--chapters", "1"])
        cli_args.validate_common_args(args)  # must not raise


class TestRunDownloadReturnValue:
    def _run(self, tmp_path, monkeypatch, failed):
        monkeypatch.setattr(app_mod.cli, "download_chapters",
                            lambda *a, **kw: ([(1, "Ch", "isi")], failed, {}))
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path / "progress")
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(lib_mod, "HISTORY_FILE", tmp_path / "history.json")
        return app_mod.run_download("11", "Story", "Penulis", [{"id": 1, "title": "Ch"}],
                                     "1", "1", tmp_path, no_library=True, timeout=5, formats=["1"])

    def test_true_when_all_chapters_succeed(self, tmp_path, monkeypatch):
        assert self._run(tmp_path, monkeypatch, []) is True

    def test_false_when_a_chapter_failed(self, tmp_path, monkeypatch):
        assert self._run(tmp_path, monkeypatch, ["Chapter 1: Ch"]) is False
