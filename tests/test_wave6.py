"""
v2.2.0 regression tests: output fidelity for existing formats.

- EPUB entries must carry the real image media type (a PNG used to be saved as image/jpeg).
- DOCX images must fit the page (width and height), not just a fixed width.
- html_to_text must drop script/style content.
- extract_chapter_images must not return the same URL twice.
"""
import io
import zipfile

from PIL import Image

from wattpdl import api, writers


def _img(fmt, w=40, h=40, color="red"):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format=fmt)
    return buf.getvalue()


class TestEpubImageMediaTypes:
    def _entries(self, path):
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            opf = zf.read("EPUB/content.opf").decode("utf-8")
        return names, opf

    def test_png_inline_image_kept_as_png(self, tmp_path):
        out = tmp_path / "a.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "Ch", "text")],
                                    images_by_idx={1: [_img("PNG")]})
        names, opf = self._entries(out)
        assert any(n.endswith("ch001_img01.png") for n in names)
        assert 'media-type="image/png"' in opf
        assert "image/jpeg" not in opf

    def test_jpeg_inline_image_stays_jpeg(self, tmp_path):
        out = tmp_path / "b.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "Ch", "text")],
                                    images_by_idx={1: [_img("JPEG")]})
        names, opf = self._entries(out)
        assert any(n.endswith("ch001_img01.jpg") for n in names)
        assert 'media-type="image/jpeg"' in opf

    def test_png_cover_kept_as_png(self, tmp_path):
        out = tmp_path / "c.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "Ch", "text")],
                                    cover_bytes=_img("PNG"))
        names, _opf = self._entries(out)
        assert any(n.endswith("cover.png") for n in names)

    def test_corrupt_image_falls_back_to_jpeg_name(self, tmp_path):
        out = tmp_path / "d.epub"
        writers.write_combined_epub(out, "T", "A", "1", [(1, "Ch", "text")],
                                    images_by_idx={1: [b"not-an-image"]})
        names, _opf = self._entries(out)
        assert any(n.endswith("ch001_img01.jpg") for n in names)


class TestDocxImageSizing:
    def test_tall_image_is_height_capped(self):
        size = writers._docx_picture_size(_img("PNG", w=800, h=20000))
        assert size is not None
        width, height = size
        assert height.inches <= 6.5 + 0.01
        assert width.inches <= 4.0 + 0.01

    def test_wide_image_is_width_capped(self):
        size = writers._docx_picture_size(_img("PNG", w=20000, h=800))
        assert size is not None
        width, height = size
        assert width.inches <= 4.0 + 0.01
        assert height.inches <= 6.5 + 0.01

    def test_normal_image_fits(self):
        width, height = writers._docx_picture_size(_img("PNG", w=400, h=300))
        assert width.inches <= 4.0 + 0.01
        assert abs((width.inches / height.inches) - (400 / 300)) < 0.01

    def test_corrupt_image_returns_none(self):
        assert writers._docx_picture_size(b"nope") is None


class TestHtmlToTextScripts:
    def test_script_content_is_removed(self):
        assert writers.html_to_text("<p>A</p><script>alert(1)</script><p>B</p>") == "A\n\nB"

    def test_style_content_is_removed(self):
        assert writers.html_to_text("<style>p{color:red}</style><p>Halo</p>") == "Halo"

    def test_multiline_script_is_removed(self):
        html = "<p>A</p><script>\nvar x = '</p>';\nif (a < b) {}\n</script><p>B</p>"
        assert writers.html_to_text(html) == "A\n\nB"

    def test_normal_paragraphs_unchanged(self):
        assert writers.html_to_text("<p>Halo</p><p>Dunia</p>") == "Halo\n\nDunia"


class TestExtractChapterImagesDedupe:
    def test_duplicate_urls_are_returned_once(self):
        html = ('<img src="https://i/a.jpg"><p>x</p>'
                '<img src="https://i/b.jpg">'
                '<img src="https://i/a.jpg">')
        assert api.extract_chapter_images(html) == ["https://i/a.jpg", "https://i/b.jpg"]
