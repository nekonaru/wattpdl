"""
v2.12.0 regression tests (wave 23: input coercion and version ordering):

- extract_chapter_images is documented for HTML strings, but programmatic
  callers can pass bytes or a non-string placeholder; the regex used to
  raise TypeError on both.
- _parse_version concatenated every digit in a component, so "2.12.0rc1"
  parsed as (2, 12, 1) and compared as NEWER than the final 2.12.0. Only
  the leading digits of each component are the release number.
- The full --help must render: argparse expands %-style placeholders in
  help text, so a stray percent sign would crash --help at startup.
"""
import pytest

from wattpdl import api, cli_args, updater


class TestExtractImagesCoercion:
    def test_none_and_int_return_empty(self):
        assert api.extract_chapter_images(None) == []
        assert api.extract_chapter_images(123) == []

    def test_bytes_are_decoded(self):
        html = b'<img src="https://example.com/a.jpg">'
        assert api.extract_chapter_images(html) == ["https://example.com/a.jpg"]

    def test_normal_string_still_works(self):
        html = '<img data-src="https://example.com/b.png">'
        assert api.extract_chapter_images(html) == ["https://example.com/b.png"]


class TestVersionParsing:
    def test_release_ordering(self):
        assert updater._parse_version("1.9.0") < updater._parse_version("1.10.0")
        assert updater._parse_version("2.11.0") < updater._parse_version("2.12.0")

    def test_prerelease_is_not_newer_than_final(self):
        rc = updater._parse_version("2.12.0rc1")
        final = updater._parse_version("2.12.0")
        assert rc <= final
        assert rc == (2, 12, 0)

    def test_beta_suffix_does_not_inflate(self):
        assert updater._parse_version("1.2.0-beta3") == (1, 2, 0)

    def test_non_string_input(self):
        assert updater._parse_version(None) == (0,)
        assert updater._parse_version(123) == (123,)


class TestHelpRenders:
    def test_full_help_formats_without_error(self):
        parser = cli_args.build_parser()
        text = parser.format_help()
        assert "--watch" in text
        assert "--dry-run" in text

    def test_version_action(self):
        parser = cli_args.build_parser()
        with pytest.raises(SystemExit) as exc:
            parser.parse_args(["--version"])
        assert exc.value.code == 0
