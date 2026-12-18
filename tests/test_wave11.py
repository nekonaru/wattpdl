"""
v2.7.0 regression tests (library-safe behavior):

- Importing wattpdl as a library must not reconfigure the host's
  stdout/stderr; the UTF-8 console setup runs from main() instead.
- An unwritable config folder no longer turns a finished download into a
  traceback: flows warn, and an explicit --config-set exits 1 with a message.
- i18n parity guard: both languages have the same keys and the same
  placeholder fields per key (a mismatch would raise KeyError at runtime).
"""
import string
import subprocess
import sys

import pytest

from wattpdl import app as app_mod
from wattpdl import cli, i18n
from wattpdl import config as config_mod
from wattpdl import library as lib_mod
from wattpdl import progress as progress_mod


class TestNoImportSideEffects:
    def test_import_does_not_touch_streams_but_setup_does(self):
        code = (
            "import io, sys, pathlib\n"
            "sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding='cp1252')\n"
            "sys.stderr = io.TextIOWrapper(io.BytesIO(), encoding='cp1252')\n"
            "import wattpdl.cli\n"
            "before = sys.stdout.encoding + ',' + sys.stderr.encoding\n"
            "wattpdl.cli.setup_console_encoding()\n"
            "after = sys.stdout.encoding + ',' + sys.stderr.encoding\n"
            "pathlib.Path(sys.argv[1]).write_text(before + '|' + after)\n"
        )
        import pathlib
        import tempfile

        target = pathlib.Path(tempfile.mkdtemp()) / "enc.txt"
        subprocess.run([sys.executable, "-c", code, str(target)], cwd="src", check=True)
        before, after = target.read_text().split("|")
        assert before == "cp1252,cp1252"   # import changed nothing
        assert after == "utf-8,utf-8"      # explicit setup does the job

    def test_main_calls_setup(self, monkeypatch):
        called = []
        monkeypatch.setattr(cli, "setup_console_encoding", lambda: called.append(1))
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--completion", "bash"])
        app_mod.main()
        assert called == [1]


class TestConfigSaveFailures:
    @pytest.fixture(autouse=True)
    def isolate(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        monkeypatch.setattr(progress_mod, "PROGRESS_DIR", tmp_path / "progress")
        monkeypatch.setattr(lib_mod, "LIBRARY_FILE", tmp_path / "library.json")
        monkeypatch.setattr(lib_mod, "HISTORY_FILE", tmp_path / "history.json")

    def test_download_survives_config_save_failure(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_mod, "save_config",
                            lambda **kw: (_ for _ in ()).throw(OSError("disk full")))
        monkeypatch.setattr(app_mod.cli, "download_chapters",
                            lambda *a, **kw: ([(1, "Ch", "isi")], [], {}))
        completed = app_mod.run_download("11", "Story", "P", [{"id": 1, "title": "Ch"}],
                                         "1", "1", tmp_path, no_library=True,
                                         timeout=5, formats=["1"])
        assert completed is True

    def test_config_set_failure_exits_1(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(config_mod, "save_config",
                            lambda **kw: (_ for _ in ()).throw(OSError("read-only")))
        monkeypatch.setattr(sys, "argv", ["wattpdl", "--config-set", "file_format=txt",
                                          "--no-update-check"])
        with pytest.raises(SystemExit) as exc:
            app_mod.main()
        assert exc.value.code == 1


class TestI18nParity:
    def test_same_keys_in_both_languages(self):
        en, id_ = i18n.MESSAGES["en"], i18n.MESSAGES["id"]
        assert set(en) == set(id_)

    def test_same_placeholders_per_key(self):
        def fields(text):
            return {f for _, f, _, _ in string.Formatter().parse(text) if f}

        en, id_ = i18n.MESSAGES["en"], i18n.MESSAGES["id"]
        mismatches = {key: (fields(en[key]), fields(id_[key]))
                      for key in en if key in id_ and fields(en[key]) != fields(id_[key])}
        assert mismatches == {}
