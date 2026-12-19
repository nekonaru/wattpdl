"""
v2.10.0 regression tests (small consistency fixes):

- The --json help text lists every command that supports it.
- Expired metadata cache files are pruned on save, so the cache folder does
  not grow forever; fresh entries and other files are kept.
- The --library table uses the same sorted order as --library --json.
"""
import io
import json
import os
import time

from rich.console import Console

from wattpdl import app as app_mod
from wattpdl import cli, cli_args, metacache
from wattpdl import library as lib_mod


class TestJsonHelpText:
    def test_help_text_mentions_every_json_command(self):
        parser = cli_args.build_parser()
        action = next(a for a in parser._actions if "--json" in a.option_strings)
        for flag in ("--library", "--check-updates", "--search", "--history", "--author-info"):
            assert flag in action.help


class TestCachePruning:
    def test_expired_files_removed_on_save(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        stale = tmp_path / "old.json"
        fresh = tmp_path / "fresh.json"
        other = tmp_path / "notes.txt"
        for path in (stale, fresh, other):
            path.write_text("{}", encoding="utf-8")
        old = time.time() - metacache.TTL_SECONDS - 60
        os.utime(stale, (old, old))
        os.utime(other, (old, old))
        metacache.save_story_cache("42", "T", "A", [], {})
        assert not stale.exists()
        assert fresh.exists()
        assert other.exists()  # only *.json cache entries are pruned
        assert (tmp_path / "42.json").exists()

    def test_prune_failure_does_not_break_save(self, tmp_path, monkeypatch):
        monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path)
        # A directory named *.json: stat works, unlink fails with OSError.
        locked = tmp_path / "locked.json"
        locked.mkdir()
        old = time.time() - metacache.TTL_SECONDS - 60
        os.utime(locked, (old, old))
        metacache.save_story_cache("42", "T", "A", [], {})
        assert locked.exists()
        assert (tmp_path / "42.json").exists()


class TestLibraryTableOrder:
    def test_table_order_matches_json(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        lib_mod.remember_story("9", "Zebra", 1)
        lib_mod.remember_story("3", "Alpha", 2)

        app_mod.run_library(cli_args.parse_args(["--library", "--json"]))
        as_json = json.loads(capsys.readouterr().out)
        assert [entry["id"] for entry in as_json] == ["3", "9"]

        printed = []
        monkeypatch.setattr(app_mod.console, "print", lambda *a, **kw: printed.extend(a))
        app_mod.run_library(cli_args.parse_args(["--library"]))
        table = next(item for item in printed if hasattr(item, "add_row"))
        renderer = Console(file=io.StringIO(), width=200, theme=cli.THEME)
        renderer.print(table)
        rendered = renderer.file.getvalue()
        assert rendered.index("Alpha") < rendered.index("Zebra")
