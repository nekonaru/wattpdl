"""
v2.12.0 regression tests (wave 22: Rich markup safety and i18n parity):

- User-controlled text (story titles, errors, paths) containing malformed
  Rich markup such as "[/x]" made console.print raise MarkupError, often
  after the download had already finished. SafeConsole falls back to
  markup-disabled printing instead of crashing.
- Every i18n key exists in both languages with the same placeholders, so a
  translated message can never crash .format() with a missing argument.
"""
import io
import re

import pytest
from rich.panel import Panel
from rich.table import Table

from wattpdl import cli as cli_mod
from wattpdl import cli_args
from wattpdl.i18n import MESSAGES


class TestSafeConsole:
    def _console(self):
        return cli_mod.SafeConsole(file=io.StringIO(), width=120, force_terminal=False)

    def test_global_console_is_safe(self):
        assert isinstance(cli_mod.console, cli_mod.SafeConsole)

    def test_bad_markup_string_does_not_raise(self):
        console = self._console()
        console.print("Judul [/danger] rusak")
        out = console.file.getvalue()
        assert "Judul" in out and "rusak" in out

    def test_bad_markup_in_table_cell(self):
        console = self._console()
        table = Table()
        table.add_column("title")
        table.add_row("Cerita [/x]")
        console.print(table)
        assert "Cerita" in console.file.getvalue()

    def test_bad_markup_in_panel(self):
        console = self._console()
        console.print(Panel("Isi [/x] panel"))
        assert "panel" in console.file.getvalue()

    def test_valid_markup_still_rendered(self):
        console = self._console()
        console.print("[bold]Hello[/bold]")
        out = console.file.getvalue()
        assert "Hello" in out
        assert "[bold]" not in out

    def test_story_info_with_hostile_title(self):
        # The story info panel prints the raw title/author from the API.
        from wattpdl.flows.common import print_story_info

        print_story_info("Hacked [/danger] Title", "Author [/x]", [{"id": 1}])


class TestSearchQueryMarkup:
    def test_hostile_query_does_not_crash_status(self, monkeypatch):
        from wattpdl.flows import batch as batch_mod

        seen = {}

        def fake_search(query, timeout=None, limit=10):
            seen["query"] = query
            return []

        monkeypatch.setattr(batch_mod.api, "search_stories", fake_search)
        args = cli_args.parse_args(["--search", "bad [/x] query"])
        # The spinner status and the no-results line both render the query;
        # neither may raise MarkupError.
        batch_mod.run_search(args)
        assert seen["query"] == "bad [/x] query"


class TestI18nParity:
    def test_keys_match(self):
        en_keys = set(MESSAGES["en"])
        id_keys = set(MESSAGES["id"])
        assert en_keys - id_keys == set()
        assert id_keys - en_keys == set()

    def test_placeholders_match(self):
        placeholder = re.compile(r"{(\w+)}")
        mismatches = []
        for key in MESSAGES["en"]:
            en_ph = set(placeholder.findall(MESSAGES["en"][key]))
            id_ph = set(placeholder.findall(MESSAGES["id"][key]))
            if en_ph != id_ph:
                mismatches.append((key, sorted(en_ph), sorted(id_ph)))
        assert mismatches == []
