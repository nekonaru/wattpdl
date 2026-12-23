"""
v2.12.0 regression tests (wave 18: flags that were silently ignored):

- --watch without --id fell through to the interactive flow, and
  --watch-notify-json without --watch (or --watch with --info) was ignored.
- --lang was not forwarded by the interactive flow, so the EPUB metadata
  language stayed at the default.
- --no-cache was not forwarded by the interactive flow either.
"""
import pytest

from wattpdl import app as app_mod
from wattpdl import cli_args
from wattpdl import config as config_mod


class TestWatchFlagValidation:
    def test_watch_requires_id(self):
        args = cli_args.parse_args(["--watch"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_watch_and_info_conflict(self):
        args = cli_args.parse_args(["--id", "1", "--watch", "--info"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_notify_json_requires_watch(self):
        args = cli_args.parse_args(["--watch-notify-json"])
        with pytest.raises(ValueError):
            cli_args.validate_common_args(args)

    def test_watch_with_id_and_notify_json_is_valid(self):
        args = cli_args.parse_args(["--id", "1", "--watch", "--watch-notify-json"])
        cli_args.validate_common_args(args)


class TestInteractiveFlagForwarding:
    def _run(self, monkeypatch, tmp_path, argv):
        monkeypatch.setattr(config_mod, "load_config",
                            lambda: {"file_format": "1", "save_dir": None, "ui_lang": None})
        monkeypatch.setattr(app_mod.cli, "get_default_download_dir", lambda create=True: tmp_path)
        fetched = {}

        def fake_fetch(story_id, use_cache=True, timeout=None, require_parts=True):
            fetched["use_cache"] = use_cache
            return "Judul", "Penulis", [{"id": 1, "title": "Ch1"}], {}

        monkeypatch.setattr(app_mod, "fetch_story_or_exit", fake_fetch)
        answers = iter(["11", "1", "1", ""])
        monkeypatch.setattr(app_mod.cli.Prompt, "ask", lambda *a, **kw: next(answers))
        monkeypatch.setattr(app_mod, "resolve_save_dir", lambda *a, **kw: tmp_path)
        calls = []
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: calls.append((a, kw)))

        app_mod.run_interactive(cli_args.parse_args(argv))
        return fetched, calls

    def test_lang_is_forwarded(self, monkeypatch, tmp_path):
        _, calls = self._run(monkeypatch, tmp_path, ["--lang", "en"])
        assert calls[0][1]["language"] == "en"

    def test_no_cache_is_forwarded(self, monkeypatch, tmp_path):
        fetched, _ = self._run(monkeypatch, tmp_path, ["--no-cache"])
        assert fetched["use_cache"] is False
