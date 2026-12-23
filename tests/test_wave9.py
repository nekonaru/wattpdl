"""
v2.5.0 regression tests (CLI argument integration and API payloads):

- Malformed Wattpad payloads (null user/title/parts, string tags, string
  author/language in search) degrade to fallbacks instead of crashing or
  exploding a tag string into single characters.
- --lang is validated as a language tag and sanitized in EPUB writers.
- A ~/ save_dir from config is expanded like --output-dir.
- Interactive mode honors CLI flags given at startup (--mode as prompt
  default, --format multi-code, --chapters/--chapter pass-through,
  --include-images, --workers > 1, --no-cover) instead of ignoring them.
- Two different stories with the same title in one batch no longer
  overwrite each other's output file.
"""
import zipfile

import pytest

from wattpdl import api, cli_args, writers
from wattpdl import app as app_mod
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows import single as single_mod
from wattpdl.flows.common import _batch_filename, resolve_save_dir


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _session_with(payload, monkeypatch):
    class Session:
        def get(self, url, params=None, timeout=None, **kw):
            return _Resp(payload)

    monkeypatch.setattr(api, "_http_session", lambda: Session())


class TestApiPayloadNormalization:
    def test_null_user_title_parts_and_string_tags(self, monkeypatch):
        _session_with({"title": None, "user": None, "parts": None, "tags": "Fantasy",
                       "description": 5, "cover": 9, "numParts": "many"}, monkeypatch)
        title, author, parts, meta = api.get_story_info("7")
        assert title == "story_7"
        assert author == "unknown"
        assert parts == []
        assert meta["tags"] == []
        assert meta["description"] == ""
        assert meta["cover_url"] is None
        assert meta["num_parts"] is None

    def test_parts_filtered_and_titles_filled(self, monkeypatch):
        _session_with({"title": "T", "user": {"name": 3}, "parts": [
            {"id": 1, "title": None}, {"title": "no id"}, "junk", {"id": 2, "title": "Real"},
        ]}, monkeypatch)
        _t, author, parts, _m = api.get_story_info("7")
        assert author == "unknown"
        assert parts == [{"id": 1, "title": "Chapter 1"}, {"id": 2, "title": "Real"}]

    def test_search_string_user_and_language_do_not_crash(self, monkeypatch):
        _session_with({"stories": [
            {"id": 1, "title": "A", "user": "bob", "language": "English", "numParts": "3"},
            {"title": "no id"},
            "junk",
            {"id": 2, "title": None, "user": {"name": "Ann"}, "language": {"name": "English"}},
        ]}, monkeypatch)
        stories = api.search_stories("x")
        assert [s["id"] for s in stories] == ["1", "2"]
        assert stories[0]["author"] == "unknown"
        assert stories[0]["language"] == ""
        assert stories[0]["num_parts"] == 0
        assert stories[1]["title"] == "story_2"
        assert stories[1]["author"] == "Ann"


class TestLangValidation:
    def test_invalid_lang_rejected(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--lang", "not a lang!!"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_regional_lang_accepted(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--lang", "en-US"])
        cli_args.validate_common_args(args)

    def test_epub_writer_sanitizes_invalid_lang(self, tmp_path):
        out = tmp_path / "x.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "C", "text")], language="not a lang!!")
        with zipfile.ZipFile(out) as zf:
            opf = zf.read("EPUB/content.opf").decode("utf-8")
        assert "<dc:language>id</dc:language>" in opf

    def test_epub_writer_keeps_valid_lang(self, tmp_path):
        out = tmp_path / "y.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "C", "text")], language="en-US")
        with zipfile.ZipFile(out) as zf:
            opf = zf.read("EPUB/content.opf").decode("utf-8")
        assert "<dc:language>en-US</dc:language>" in opf


class TestConfigTildeExpansion:
    def test_saved_tilde_dir_is_expanded(self):
        resolved = resolve_save_dir("", {"save_dir": "~/Books"}, create_dirs=False)
        assert "~" not in str(resolved)
        assert resolved.name == "Books"


class TestInteractiveHonorsCliArgs:
    def test_flags_become_defaults(self, monkeypatch, tmp_path):
        parts = [{"id": i, "title": f"Ch{i}"} for i in range(1, 6)]
        monkeypatch.setattr(app_mod, "fetch_story_or_exit",
                            lambda sid, use_cache=True, timeout=None: ("T", "A", parts, {"cover_url": "https://i/c.jpg"}))
        prompt_defaults = []
        answers = iter(["11", ""])  # story id, custom folder

        def fake_ask(*a, **kw):
            if "choices" in kw:
                prompt_defaults.append(kw.get("default"))
                return kw.get("default")
            return next(answers)

        monkeypatch.setattr(app_mod.cli.Prompt, "ask", fake_ask)
        format_asked = []
        monkeypatch.setattr(app_mod, "_ask_file_format", lambda config: format_asked.append(1) or "1")
        images_asked = []
        monkeypatch.setattr(app_mod, "_ask_include_images", lambda f: images_asked.append(1) or False)
        confirms = []
        monkeypatch.setattr(app_mod.cli.Confirm, "ask", lambda *a, **kw: confirms.append(1) or False)
        cover_seen = {}
        monkeypatch.setattr(single_mod, "fetch_cover",
                            lambda meta, no_cover, codes, timeout=None: cover_seen.update(
                                {"no_cover": no_cover, "codes": codes}))
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        captured = {}
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: captured.update({"a": a, "kw": kw}))
        args = cli_args.parse_args(["--mode", "3", "--chapters", "2", "--format", "txt,epub",
                                    "--include-images", "--no-cover", "--workers", "3"])
        app_mod.run_interactive(args)
        assert prompt_defaults == ["3"]          # mode prompt defaulted from --mode
        assert format_asked == []                # --format given, no format prompt
        assert images_asked == []                # --include-images given, no images prompt
        assert confirms == []                    # --workers 3 given, no parallel prompt
        assert captured["a"][4] == "3"           # mode positional
        assert captured["kw"]["chapters_arg"] == "2"
        assert captured["kw"]["formats"] == ["1", "3"]
        assert captured["kw"]["include_images"] is True
        assert captured["kw"]["workers"] == 3
        assert cover_seen == {"no_cover": True, "codes": ["1", "3"]}


class TestBatchSameTitle:
    def test_batch_filename_helper(self):
        seen = {}
        assert _batch_filename("Same", "101", seen) is None
        assert _batch_filename("Same", "101", seen) is None
        assert _batch_filename("Same", "102", seen) == "Same (102)"
        assert _batch_filename("Same", "103", seen, explicit="Mine") == "Mine"

    def test_same_title_stories_get_distinct_files(self, monkeypatch, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        list_file = tmp_path / "ids.txt"
        list_file.write_text("101\n102\n", encoding="utf-8")
        monkeypatch.setattr(app_mod, "_fetch_story_tolerant",
                            lambda sid, timeout=None: (("Same Title", "A", [{"id": int(sid), "title": "Ch"}], {}), None))
        monkeypatch.setattr(app_mod.cli, "download_chapters",
                            lambda indexed, **kw: ([(i, p.get("title", "C"), f"text-{p['id']}")
                                                    for i, p in indexed], [], {}))
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": str(out), "ui_lang": None})
        monkeypatch.setattr(config_mod, "save_config", lambda **kw: None)
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: out)
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path / "progress")
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(lib_mod, "HISTORY_FILE", tmp_path / "history.json")
        args = cli_args.parse_args(["--file", str(list_file), "--mode", "1"])
        app_mod.run_file_mode(args)
        files = sorted(p.name for p in out.iterdir())
        assert files == ["Same_Title.txt", "Same_Title_102.txt"]
        assert "text-101" in (out / "Same_Title.txt").read_text(encoding="utf-8")
        assert "text-102" in (out / "Same_Title_102.txt").read_text(encoding="utf-8")
