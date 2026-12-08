"""
v2.1.0 regression tests: append-only resume journal, watch keeping its
progress, and always-written reports.
"""
import json

import pytest

from wattpdl import app as app_mod
from wattpdl import cli_args, config, metacache, progress


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(progress, "PROGRESS_DIR", tmp_path / "progress")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(metacache, "CACHE_DIR", tmp_path / "cache")
    yield
    monkeypatch.setattr(progress, "PROGRESS_DIR", tmp_path / "progress")


class TestProgressJournal:
    def test_mark_done_appends_one_line_per_chapter(self):
        store = progress.ProgressStore("1")
        store.mark_done(10, "Ch 10", "aaa")
        store.mark_done(11, "Ch 11", "bbb")
        journal = progress.PROGRESS_DIR / "1.jsonl"
        lines = journal.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2
        assert json.loads(lines[0])["id"] == "10"

    def test_reload_returns_every_chapter(self):
        store = progress.ProgressStore("2")
        for i in range(5):
            store.mark_done(i, f"Ch {i}", f"text {i}")
        reloaded = progress.load_progress("2")
        assert len(reloaded) == 5
        assert reloaded["4"]["text"] == "text 4"

    def test_legacy_json_is_still_read_and_overridden_by_journal(self):
        progress.PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
        (progress.PROGRESS_DIR / "3.json").write_text(
            json.dumps({"7": {"title": "old", "text": "legacy"},
                        "8": {"title": "only", "text": "legacy only"}}),
            encoding="utf-8",
        )
        store = progress.ProgressStore("3")
        store.mark_done(7, "new", "from journal")
        data = progress.load_progress("3")
        assert data["7"]["text"] == "from journal"
        assert data["8"]["text"] == "legacy only"

    def test_corrupt_journal_line_is_skipped(self):
        progress.PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
        (progress.PROGRESS_DIR / "4.jsonl").write_text(
            '{"id": "1", "title": "ok", "text": "good"}\n{"id": "2", "titl\n',
            encoding="utf-8",
        )
        data = progress.load_progress("4")
        assert list(data) == ["1"]

    def test_clear_removes_both_files(self):
        store = progress.ProgressStore("5")
        store.mark_done(1, "Ch", "text")
        progress.PROGRESS_DIR.joinpath("5.json").write_text("{}", encoding="utf-8")
        store.clear()
        assert not (progress.PROGRESS_DIR / "5.jsonl").exists()
        assert not (progress.PROGRESS_DIR / "5.json").exists()

    def test_duplicate_saves_keep_the_latest(self):
        progress.save_chapter_progress("6", 1, "v1", "first")
        progress.save_chapter_progress("6", 1, "v2", "second")
        assert progress.load_progress("6")["1"]["text"] == "second"


class TestWatchKeepsProgress:
    def test_watch_passes_keep_progress(self, monkeypatch):
        counts = iter([2])
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda story_id, timeout=None: ("T", "A", [{"id": i} for i in range(next(counts))], {}))
        captured = {}
        monkeypatch.setattr(app_mod, "run_download", lambda *a, **kw: captured.update(kw))
        args = cli_args.parse_args(["--id", "1", "--mode", "1", "--watch",
                                    "--watch-interval", "1", "--watch-max-iterations", "1"])
        app_mod.run_watch(args)
        assert captured.get("keep_progress_on_success") is True


class TestReportAlwaysWritten:
    def test_empty_report_still_written(self, tmp_path, monkeypatch):
        monkeypatch.setattr(app_mod.api, "get_story_info",
                            lambda story_id, timeout=None: ("T", "A", [{"id": 1, "title": "Ch"}], {}))
        written = []
        monkeypatch.setattr(app_mod, "write_report", lambda path, entries=None: written.append(path))
        import sys

        monkeypatch.setattr(sys, "argv", ["wattpdl", "--id", "1", "--mode", "1", "--dry-run",
                                         "--report", str(tmp_path / "r.json"), "--no-update-check"])
        app_mod.main()
        assert written == [str(tmp_path / "r.json")]
