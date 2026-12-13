"""
v2.3.0 regression tests (deep hardening of existing features):

- html_to_text keeps block structure (div/li/headings) instead of gluing words.
- The cover is fetched when ANY requested format embeds it (txt,epub), not
  only when the first format does.
- Resume journal stores inline image URLs, so resumed/watch chapters keep
  their images; corrupt journal entries are ignored instead of crashing.
- Corrupt local state (metacache/updater timestamps, config values, library
  entries) degrades to defaults instead of raising TypeError/AttributeError.
- main() validates arguments before every flow (no traceback for a bad
  --config-set, no silently ignored conflicting flags), --json is accepted
  for --history/--author-info, and --workers 0 is rejected for batch flows.
"""
import json
import sys

import pytest

from wattpdl import api, cli, cli_args, metacache, updater
from wattpdl import app as app_mod
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows.common import fetch_cover
from wattpdl.writers import html_to_text


class TestHtmlToTextBlocks:
    def test_divs_are_separated(self):
        assert html_to_text("<div>Hello</div><div>World</div>") == "Hello\n\nWorld"

    def test_list_items_become_lines(self):
        assert html_to_text("<ul><li>One</li><li>Two</li></ul>") == "- One\n- Two"

    def test_heading_is_a_paragraph_break(self):
        assert html_to_text("<h2>Title</h2><p>Body</p>") == "Title\n\nBody"

    def test_script_close_tag_with_space(self):
        assert html_to_text("<p>A</p><script>x</script ><p>B</p>") == "A\n\nB"

    def test_nbsp_becomes_plain_space(self):
        assert html_to_text("<p>A&nbsp;B</p>") == "A B"

    def test_plain_paragraphs_unchanged(self):
        assert html_to_text("<p>Halo</p><p>Dunia</p>") == "Halo\n\nDunia"


class TestFetchCoverMultiFormat:
    def test_cover_fetched_when_epub_is_second_format(self, monkeypatch):
        monkeypatch.setattr(api, "download_cover_image", lambda url, timeout=None: b"IMG")
        meta = {"cover_url": "https://i/cover.jpg"}
        assert fetch_cover(meta, False, ["1", "3"]) == b"IMG"

    def test_no_cover_for_text_only_formats(self, monkeypatch):
        monkeypatch.setattr(api, "download_cover_image", lambda url, timeout=None: b"IMG")
        meta = {"cover_url": "https://i/cover.jpg"}
        assert fetch_cover(meta, False, ["1", "4"]) is None

    def test_single_string_code_still_works(self, monkeypatch):
        monkeypatch.setattr(api, "download_cover_image", lambda url, timeout=None: b"IMG")
        meta = {"cover_url": "https://i/cover.jpg"}
        assert fetch_cover(meta, False, "3") == b"IMG"


class TestProgressHardening:
    def test_journal_roundtrips_image_urls(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        store = progress_mod.ProgressStore("42")
        store.mark_done("p1", "Ch1", "text", image_urls=["https://i/a.jpg"])
        loaded = progress_mod.load_progress("42")
        assert loaded["p1"] == {"title": "Ch1", "text": "text", "images": ["https://i/a.jpg"]}

    def test_corrupt_entries_are_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        lines = [
            {"id": "good", "title": "T", "text": "ok"},
            {"id": "missing_text", "title": "T"},
            {"id": "text_not_str", "title": "T", "text": 123},
            {"id": "bad_title", "title": 9, "text": "ok2", "images": "nope"},
            {"id": "bad_images", "title": "T", "text": "ok3", "images": [1, 2]},
        ]
        (tmp_path / "42.jsonl").write_text(
            "\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
        loaded = progress_mod.load_progress("42")
        assert set(loaded) == {"good", "bad_title", "bad_images"}
        assert loaded["bad_title"]["title"] == ""
        assert "images" not in loaded["bad_title"]
        assert "images" not in loaded["bad_images"]


class TestResumeImagesAndCorruptCache:
    def _setup(self, tmp_path, monkeypatch, journal_text):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        (tmp_path / "42.jsonl").write_text(journal_text, encoding="utf-8")
        monkeypatch.setattr(api, "download_image",
                            lambda url, timeout=None: b"IMG:" + url.encode())
        monkeypatch.setattr(api, "get_chapter_html",
                            lambda part_id, **kw: (_ for _ in ()).throw(AssertionError("must not fetch")))

    def test_cached_chapter_refetches_stored_images(self, tmp_path, monkeypatch):
        entry = {"id": "p1", "title": "Ch1", "text": "cached", "images": ["https://i/a.jpg"]}
        self._setup(tmp_path, monkeypatch, json.dumps(entry) + "\n")
        results, failed, images = cli.download_chapters(
            [(1, {"id": "p1", "title": "Ch1"})], story_id="42", include_images=True)
        assert results == [(1, "Ch1", "cached")]
        assert failed == []
        assert images == {1: [b"IMG:https://i/a.jpg"]}

    def test_legacy_cached_chapter_without_urls_has_no_images(self, tmp_path, monkeypatch):
        entry = {"id": "p1", "title": "Ch1", "text": "cached"}
        self._setup(tmp_path, monkeypatch, json.dumps(entry) + "\n")
        _r, _f, images = cli.download_chapters(
            [(1, {"id": "p1", "title": "Ch1"})], story_id="42", include_images=True)
        assert images == {}

    def test_corrupt_journal_entry_falls_back_to_fresh_fetch(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        (tmp_path / "42.jsonl").write_text(json.dumps({"id": "p1"}) + "\n", encoding="utf-8")
        monkeypatch.setattr(api, "get_chapter_html", lambda part_id, **kw: "<p>fresh</p>")
        results, failed, _i = cli.download_chapters([(1, {"id": "p1", "title": "Ch1"})], story_id="42")
        assert results == [(1, "Ch1", "fresh")]
        assert failed == []

    def test_fresh_download_stores_image_urls_for_resume(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        monkeypatch.setattr(api, "get_chapter_html",
                            lambda part_id, **kw: '<p>x</p><img src="https://i/a.jpg">')
        monkeypatch.setattr(api, "download_image", lambda url, timeout=None: b"IMG")
        cli.download_chapters([(1, {"id": "p1", "title": "Ch1"})], story_id="42", include_images=True)
        assert progress_mod.load_progress("42")["p1"]["images"] == ["https://i/a.jpg"]

    def test_zero_workers_is_clamped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path)
        monkeypatch.setattr(api, "get_chapter_html", lambda part_id, **kw: "<p>fresh</p>")
        results, failed, _i = cli.download_chapters(
            [(1, {"id": "p1", "title": "Ch1"})], story_id=None, max_workers=0)
        assert results == [(1, "Ch1", "fresh")]
        assert failed == []


class TestCorruptLocalState:
    def test_metacache_string_timestamp_is_a_miss(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        (tmp_path / "42.json").write_text(json.dumps(
            {"cached_at": "soon", "title": "T", "author": "A", "parts": [], "meta": {}}), encoding="utf-8")
        assert metacache.get_cached_story("42") is None

    def test_metacache_bad_parts_type_is_a_miss(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        import time

        (tmp_path / "42.json").write_text(json.dumps(
            {"cached_at": time.time(), "title": "T", "author": "A", "parts": "x", "meta": {}}), encoding="utf-8")
        assert metacache.get_cached_story("42") is None

    def test_updater_string_timestamp_refetches(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater, "CACHE_FILE", tmp_path / "uc.json")
        (tmp_path / "uc.json").write_text(json.dumps(
            {"checked_at": "yesterday", "latest_version": "99.0.0"}), encoding="utf-8")

        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"info": {"version": updater.__version__}}

        monkeypatch.setattr(api, "_http_session", lambda: type("S", (), {"get": lambda self, url, timeout=None: Resp()})())
        assert updater.check_for_update() is None

    def test_config_bad_types_fall_back_to_defaults(self, tmp_path, monkeypatch):
        cfg = tmp_path / "config.json"
        monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg)
        cfg.write_text(json.dumps({"save_dir": 123, "ui_lang": "xx", "file_format": "9"}), encoding="utf-8")
        loaded = config_mod.load_config()
        assert loaded["save_dir"] is None
        assert loaded["ui_lang"] is None
        assert loaded["file_format"] == "1"

    def test_library_and_history_filter_non_dict_entries(self, tmp_path, monkeypatch):
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "lib.json")
        monkeypatch.setattr(lib_mod, "HISTORY_FILE", tmp_path / "hist.json")
        (tmp_path / "lib.json").write_text(json.dumps({"1": "oops", "2": {"title": "T"}}), encoding="utf-8")
        (tmp_path / "hist.json").write_text(json.dumps(["oops", {"title": "T"}]), encoding="utf-8")
        assert lib_mod.load_library() == {"2": {"title": "T"}}
        assert lib_mod.load_history() == [{"title": "T"}]


class TestValidationAndRouting:
    def test_workers_zero_rejected_for_batch_user(self):
        args = cli_args.parse_args(["--user", "bob", "--workers", "0"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_history_json_accepted(self):
        args = cli_args.parse_args(["--history", "--json"])
        cli_args.validate_common_args(args)  # must not raise

    def test_author_info_json_accepted(self):
        args = cli_args.parse_args(["--author-info", "bob", "--json"])
        cli_args.validate_common_args(args)

    def test_author_info_bad_username_rejected(self):
        args = cli_args.parse_args(["--author-info", "bad name!"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_check_updates_conflicts_with_id(self):
        args = cli_args.parse_args(["--check-updates", "--id", "1", "--mode", "1"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_main_bad_config_set_exits_cleanly(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--config-set", "badformat", "--no-update-check"])
        with pytest.raises(SystemExit) as exc:
            app_mod.main()
        assert exc.value.code == 1

    def test_main_doctor_with_id_exits_cleanly(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--doctor", "--id", "1", "--no-update-check"])
        with pytest.raises(SystemExit) as exc:
            app_mod.main()
        assert exc.value.code == 1


class TestApiHardening:
    def test_author_username_is_url_quoted(self, monkeypatch):
        seen = {}

        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"stories": []}

        class Session:
            def get(self, url, timeout=None, **kw):
                seen["url"] = url
                return Resp()

        monkeypatch.setattr(api, "_http_session", lambda: Session())
        assert api.get_author_stories("a/b?x=1") == []
        assert "a%2Fb%3Fx%3D1" in seen["url"]

    def test_set_proxy_syncs_existing_session(self):
        api.set_proxy("http://127.0.0.1:9")
        try:
            assert api._http_session().proxies.get("https") == "http://127.0.0.1:9"
        finally:
            api.set_proxy(None)
            api._http_session()
