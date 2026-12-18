"""
v2.9.0 regression tests (clean exits and text decoding):

- Piping stdout into a reader that quits early (head, pager) used to end
  with an "Exception ignored while flushing sys.stdout" traceback and exit
  code 120. main() now flushes quietly and redirects stdout to devnull.
- Chapter text without a charset in the Content-Type header is decoded as
  UTF-8 instead of requests' ISO-8859-1 fallback, which mangles accents and
  emoji.
"""
import os
import subprocess
import sys

import responses as responses_lib

from wattpdl import api


class TestBrokenPipe:
    def test_closed_reader_exits_quietly(self):
        env = dict(os.environ, PYTHONPATH="src", PYTHONIOENCODING="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-m", "wattpdl", "--completion", "bash"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        )
        proc.stdout.close()  # the reader goes away immediately
        proc.wait(timeout=60)
        stderr = proc.stderr.read().decode(errors="replace")
        proc.stderr.close()
        assert proc.returncode == 0
        assert "Exception ignored" not in stderr
        assert "BrokenPipe" not in stderr


class TestChapterCharset:
    @responses_lib.activate
    def test_missing_charset_decodes_as_utf8(self):
        body = "<p>café ñ 🎉</p>".encode()
        responses_lib.add(
            responses_lib.GET, api.CHAPTER_TEXT_URL.format(part_id=5),
            body=body, status=200, headers={"Content-Type": "text/plain"},
        )
        assert api.get_chapter_html(5, retries=1) == "<p>café ñ 🎉</p>"

    @responses_lib.activate
    def test_explicit_charset_is_respected(self):
        body = "<p>café</p>".encode()
        responses_lib.add(
            responses_lib.GET, api.CHAPTER_TEXT_URL.format(part_id=6),
            body=body, status=200, headers={"Content-Type": "text/plain; charset=UTF-8"},
        )
        assert api.get_chapter_html(6, retries=1) == "<p>café</p>"
