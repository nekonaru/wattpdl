"""
v2.8.0 regression tests (input hygiene and cached-state consistency):

- Control characters (from entities like &#11; or odd API metadata) used to
  abort the whole DOCX/EPUB write with a ValueError from lxml. They are now
  stripped: html_to_text cleans chapter text for every format, and the
  DOCX/EPUB writers clean titles/metadata too.
- A --file list saved with a UTF-8 BOM (Windows Notepad) no longer breaks a
  numeric ID on the first line.
- fetch_story_or_exit applies the "no chapters" check to cached results as
  well (the cache used to bypass it), while --info still shows metadata for
  a story without accessible chapters.
- --proxy must have a real host, not just a scheme.
"""
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest

from wattpdl import app as app_mod
from wattpdl import cli_args, metacache, writers
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod
from wattpdl.flows import common as common_mod
from wattpdl.writers import html_to_text

CTRL_TEXT = "text\x0bwith\x0ccontrol and \x01more"


class TestControlCharacters:
    def test_html_to_text_strips_control_chars(self):
        assert html_to_text("<p>a&#11;b&#12;c</p>") == "abc"
        # Tabs and newlines are legitimate text and must survive.
        assert html_to_text("<p>keep\ttab and\nnewline</p>") == "keep\ttab and\nnewline"

    def test_docx_write_survives_control_chars(self, tmp_path):
        out = tmp_path / "x.docx"
        writers.write_combined_docx(out, "T\x01", "A\x02", "1",
                                    [(1, "Ch\x0b", CTRL_TEXT)], meta={"tags": ["Fan\x01tasy"]})
        with zipfile.ZipFile(out) as zf:
            for name in zf.namelist():
                if name.endswith(".xml"):
                    ET.fromstring(zf.read(name))  # must be valid XML

    def test_epub_write_survives_control_chars(self, tmp_path):
        out = tmp_path / "x.epub"
        writers.write_combined_epub(out, "T\x00itle", "A", "1", [(1, "Ch\x01", CTRL_TEXT)],
                                    meta={"description": "de\x01sc", "tags": ["Fan\x01tasy"]})
        with zipfile.ZipFile(out) as zf:
            for name in zf.namelist():
                if name.endswith((".xhtml", ".opf", ".ncx")):
                    ET.fromstring(zf.read(name))

    def test_separate_epub_zip_survives_control_chars(self, tmp_path):
        out = tmp_path / "sep.zip"
        writers.write_separate_epub_zip(out, "T", "A", "1", [(1, "Ch\x01", CTRL_TEXT)])
        with zipfile.ZipFile(out) as zf:
            assert zf.namelist()


class TestFileListBom:
    def test_bom_file_numeric_id_is_read(self, monkeypatch, tmp_path):
        list_file = tmp_path / "ids.txt"
        list_file.write_bytes(b"\xef\xbb\xbf22\n")
        seen = []
        monkeypatch.setattr(common_mod, "_fetch_story_tolerant",
                            lambda sid, timeout=None: (("T", "A", [{"id": 1, "title": "C"}], {}), None))
        monkeypatch.setattr(app_mod, "_fetch_story_tolerant",
                            lambda sid, timeout=None: (("T", "A", [{"id": 1, "title": "C"}], {}), None))
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: seen.append(a[0]) or True)
        monkeypatch.setattr(common_mod, "fetch_cover", lambda *a, **kw: None)
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(lib_mod, "HISTORY_FILE", tmp_path / "history.json")
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path / "progress")
        args = cli_args.parse_args(["--file", str(list_file), "--mode", "1", "--dry-run"])
        app_mod.run_file_mode(args)
        assert seen == ["22"]


class TestCachedEmptyStory:
    def test_cached_empty_parts_still_exit_for_download(self, monkeypatch):
        monkeypatch.setattr(metacache, "get_cached_story", lambda sid: ("T", "A", [], {}))
        with pytest.raises(SystemExit):
            common_mod.fetch_story_or_exit("1")

    def test_require_parts_false_returns_metadata(self, monkeypatch):
        monkeypatch.setattr(metacache, "get_cached_story", lambda sid: ("T", "A", [], {"description": "d"}))
        title, _author, parts, meta = common_mod.fetch_story_or_exit("1", require_parts=False)
        assert title == "T" and parts == [] and meta["description"] == "d"

    def test_info_flow_shows_story_without_chapters(self, monkeypatch, tmp_path):
        monkeypatch.setattr(metacache, "get_cached_story", lambda sid: ("T", "A", [], {"description": "d"}))
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        args = cli_args.parse_args(["--id", "1", "--info"])
        app_mod.run_info(args)  # must not exit


class TestProxyValidation:
    def test_scheme_without_host_rejected(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--proxy", "http://"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_valid_proxy_accepted(self):
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--proxy", "http://127.0.0.1:8080"])
        cli_args.validate_common_args(args)
