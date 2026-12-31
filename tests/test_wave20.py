"""
v2.12.0 regression tests (wave 20: writers tolerate non-string fields):

- Programmatic use with a numeric title/author, a None chapter text, or
  metadata whose tags/description/create_date are not strings crashed the
  txt/md/pdf writers (TypeError on write/join/escape), even though the
  docx/epub writers already stringified through _clean_xml_text.
- _clean_meta now coerces every field it passes on, and _clean_xml_text /
  safe_filename / html_to_text accept non-strings instead of raising.
"""
import pytest

from wattpdl import writers


class TestNonStringFields:
    def test_combined_txt_non_string(self, tmp_path):
        path = tmp_path / "x.txt"
        writers.write_combined_txt(path, 123, None, "1", [(1, 456, None), (2, "C2", 789)])
        content = path.read_text(encoding="utf-8")
        assert content.startswith("123\nby \n")
        assert "456" in content
        assert "789" in content

    def test_combined_md_non_string_meta(self, tmp_path):
        path = tmp_path / "x.md"
        writers.write_combined_md(
            path, 123, None, "1", [(1, 456, None)],
            meta={"tags": [1, "Fantasy"], "description": 42})
        content = path.read_text(encoding="utf-8")
        assert content.startswith("# 123\n\n**by** \n\n")
        assert "1, Fantasy" in content
        assert "&gt; 42" in content or "> 42" in content

    def test_combined_md_string_tags(self, tmp_path):
        path = tmp_path / "x.md"
        writers.write_combined_md(path, "T", "A", "1", [(1, "C", "text")],
                                  meta={"tags": "Fantasy"})
        assert "Fantasy" in path.read_text(encoding="utf-8")

    def test_separate_md_zip_and_zip_non_string(self, tmp_path):
        writers.write_separate_md_zip(tmp_path / "a.zip", 123, None, "1",
                                      [(1, 456, None)], meta={"tags": [7]})
        writers.write_separate_zip(tmp_path / "b.zip", 123, None, "1", [(1, 456, None)])
        assert (tmp_path / "a.zip").exists()
        assert (tmp_path / "b.zip").exists()

    def test_combined_pdf_non_string(self, tmp_path):
        path = tmp_path / "x.pdf"
        writers.write_combined_pdf(
            path, 123, None, "1", [(1, 456, None)],
            meta={"tags": [1, 2], "description": 5})
        assert path.read_bytes().startswith(b"%PDF")

    def test_separate_pdf_zip_non_string(self, tmp_path):
        path = tmp_path / "x.zip"
        writers.write_separate_pdf_zip(
            path, 123, None, "1", [(1, 456, None)],
            meta={"tags": [1], "description": 5})
        assert path.exists()

    def test_combined_epub_non_string(self, tmp_path):
        path = tmp_path / "x.epub"
        writers.write_combined_epub(
            path, 123, None, "1", [(1, 456, None)],
            meta={"tags": [1, None, "ok"], "description": 5, "create_date": 2020})
        assert path.exists()

    def test_combined_docx_non_string(self, tmp_path):
        path = tmp_path / "x.docx"
        writers.write_combined_docx(path, 123, None, "1", [(1, 456, None)],
                                    meta={"tags": [1, 2], "description": 5})
        assert path.exists()


class TestHelpersAcceptNonStrings:
    def test_clean_xml_text_coerces(self):
        assert writers._clean_xml_text(123) == "123"
        assert writers._clean_xml_text(None) == ""

    def test_safe_filename_coerces(self):
        assert writers.safe_filename(123) == "123"
        assert writers.safe_filename(None) == "wattpad_story"

    def test_html_to_text_coerces(self):
        assert writers.html_to_text(123) == "123"
        assert writers.html_to_text(None) == ""

    def test_clean_meta_normalizes(self):
        cleaned = writers._clean_meta({"tags": "Fantasy", "description": 42,
                                       "create_date": 2020})
        assert cleaned["tags"] == ["Fantasy"]
        assert cleaned["description"] == "42"
        assert cleaned["create_date"] == "2020"
        assert writers._clean_meta("junk") == {}
        assert writers._clean_meta(None) == {}
