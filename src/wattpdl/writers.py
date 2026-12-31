"""
Text conversion and output file writing module.
Contains every function that turns raw chapter text into
.txt / .docx / .epub / .md / .pdf / .zip files on disk. No network logic or CLI display here.
"""
import contextlib
import html
import os
import pathlib
import re
import sys
import tempfile
import zipfile

from .i18n import t


@contextlib.contextmanager
def _atomic_output(path):
    """Write to a temporary file in the target folder, then rename it into place.
    A crash or write error never leaves a half-written output file behind."""
    path = pathlib.Path(path)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".wattpdl-{path.stem}-", suffix=path.suffix, dir=str(path.parent)
    )
    os.close(fd)
    try:
        yield pathlib.Path(tmp_name)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_xml_text(value) -> str:
    """Remove control characters that XML-based formats (DOCX, EPUB) cannot
    represent. A single one of them made lxml abort the whole file write
    ("All strings must be XML compatible"), losing the entire download.
    Newlines and tabs are kept on purpose."""
    return _CONTROL_CHARS_RE.sub("", _as_text(value))


def _as_text(value) -> str:
    """Coerce a possibly non-string value (from programmatic use with a
    numeric title, a None chapter text, ...) to text instead of letting the
    writers crash on f.write(). Only None becomes empty; other values are
    stringified so a numeric title still shows up."""
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def html_to_text(raw_html: str) -> str:
    """Convert Wattpad HTML to clean plain text."""
    # Drop script/style blocks with their content first: stripping only the
    # tags would leave JavaScript/CSS text inside the downloaded chapter.
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", "", _as_text(raw_html), flags=re.IGNORECASE | re.DOTALL)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Block-level elements become paragraph breaks; list items become "- " lines.
    # Without this, text in <div>/<li>/<h2> blocks was glued together with no
    # separator at all (for example "HelloWorld").
    text = re.sub(r"</(p|div|h[1-6]|blockquote|tr)\b[^>]*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<li\b[^>]*>", "\n- ", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>",  "\n",   text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>",   "",     text)
    text = html.unescape(text).replace("\xa0", " ")
    # Entities like &#11; decode into control characters that would later
    # break the DOCX/EPUB writers; drop them once, here, for every format.
    text = _clean_xml_text(text)
    text = re.sub(r"\n{3,}",    "\n\n", text)
    return text.strip()


def _image_extension_and_media_type(img_bytes: bytes) -> tuple:
    """Sniff the real image format so EPUB entries get a matching file name
    and media type (a PNG saved as image/jpeg can be rejected by strict readers).
    Falls back to JPEG when the bytes are unreadable."""
    import io

    fallback = (".jpg", "image/jpeg")
    try:
        from PIL import Image

        with Image.open(io.BytesIO(img_bytes)) as img:
            fmt = (img.format or "").lower()
    except Exception:
        return fallback
    return {
        "jpeg": (".jpg", "image/jpeg"),
        "png": (".png", "image/png"),
        "gif": (".gif", "image/gif"),
        "webp": (".webp", "image/webp"),
        "bmp": (".bmp", "image/bmp"),
        "tiff": (".tiff", "image/tiff"),
    }.get(fmt, fallback)


_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(name: str, max_length: int = 100) -> str:
    """Make a file name that is safe on all operating systems.

    Wattpad story/chapter titles are sometimes very long (common for
    long/"clickbait" style titles). They are cut to `max_length` so the final file name
    (which in some places combines the story title + chapter title,
    see mode 4 in app.py) does not exceed the operating system's file name length
    limit (e.g. 255 bytes on Linux/macOS) and cause an unhandled
    OSError "File name too long" when saving.

    It also avoids Windows reserved device names (CON, AUX, PRN, NUL,
    COM1-9, LPT1-9): if a chapter title happens to be just one such word
    (rare, but possible), saving a file with that name would always
    fail on Windows regardless of the extension.
    """
    name = _as_text(name)
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = re.sub(r"[^\w\s\-]", "", name).strip()
    name = re.sub(r"\s+", "_", name)
    # The cap is in bytes, not characters: the OS limit is 255 bytes on Linux/macOS,
    # and multibyte titles (CJK, emoji) can exceed that long before 100 characters.
    encoded = name.encode("utf-8")
    if len(encoded) > max_length:
        name = encoded[:max_length].decode("utf-8", errors="ignore").rstrip("_")
    if not name:
        return "wattpad_story"
    if name.upper() in _WINDOWS_RESERVED_NAMES:
        name = f"_{name}"
    return name


def check_docx_available(console=None) -> None:
    """Make sure the python-docx library is installed before it is used."""
    try:
        import docx  # noqa: F401
    except ImportError:
        if console:
            console.print(f"[danger]{t('lib.missing', lib='python-docx')}[/danger]")
            console.print(f"[muted]{t('lib.run')}[/muted] [accent]pip install python-docx[/accent]")
        else:
            print(t("lib.missing_plain", lib="python-docx"))
        sys.exit(1)


def check_epub_available(console=None) -> None:
    """Make sure the EbookLib library is installed before it is used."""
    try:
        import ebooklib  # noqa: F401
    except ImportError:
        if console:
            console.print(f"[danger]{t('lib.missing', lib='EbookLib')}[/danger]")
            console.print(f"[muted]{t('lib.run')}[/muted] [accent]pip install EbookLib[/accent]")
        else:
            print(t("lib.missing_plain", lib="EbookLib"))
        sys.exit(1)


def _story_header_lines(title: str, author: str, story_id: str) -> list:
    """The title / author / source header used by every plain-text style output
    (.txt combined, 000_info.txt in zip mode)."""
    return [
        _as_text(title),
        f"by {_as_text(author)}",
        f"Source: https://www.wattpad.com/story/{story_id}",
    ]


def write_combined_txt(path: pathlib.Path, title: str, author: str, story_id: str, results: list) -> None:
    """Write all the given chapters into one .txt file."""
    with _atomic_output(path) as tmp, open(tmp, "w", encoding="utf-8") as f:
        for line in _story_header_lines(title, author, story_id):
            f.write(f"{line}\n")
        f.write(f"\n{'=' * 50}\n\n")
        for _, chapter_title, text in results:
            f.write(f"\n\n{'#' * 5} {_as_text(chapter_title)} {'#' * 5}\n\n")
            f.write(_as_text(text))
            f.write("\n")


def write_combined_md(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                       meta: dict = None) -> None:
    """Write all the given chapters into one Markdown (.md) file."""
    meta = _clean_meta(meta) if isinstance(meta, dict) else {}
    with _atomic_output(path) as tmp, open(tmp, "w", encoding="utf-8") as f:
        f.write(f"# {_as_text(title)}\n\n")
        f.write(f"**by** {_as_text(author)}\n\n")
        if meta.get("tags"):
            f.write(f"**Genre**: {', '.join(meta['tags'])}\n\n")
        if meta.get("description"):
            f.write(f"> {meta['description']}\n\n")
        f.write(f"Source: <https://www.wattpad.com/story/{story_id}>\n\n")
        f.write("---\n")
        for _, chapter_title, text in results:
            f.write(f"\n## {_as_text(chapter_title)}\n\n")
            for para in _as_text(text).split("\n\n"):
                para = para.strip()
                if para:
                    f.write(f"{para}\n\n")


def write_separate_md_zip(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                           meta: dict = None) -> None:
    """Write each chapter as a separate .md file, packed into one .zip."""
    meta = _clean_meta(meta) if isinstance(meta, dict) else {}
    with _atomic_output(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        info_lines = [f"# {_as_text(title)}", "", f"**by** {_as_text(author)}"]
        if meta.get("tags"):
            info_lines.append(f"**Genre**: {', '.join(meta['tags'])}")
        if meta.get("description"):
            info_lines.append(f"\n> {meta['description']}")
        info_lines.append(f"\nSource: <https://www.wattpad.com/story/{story_id}>")
        zf.writestr("000_info.md", "\n".join(info_lines) + "\n")
        for idx, chapter_title, text in results:
            fname = f"{idx:03d}_{safe_filename(_as_text(chapter_title))}.md"
            body = "\n\n".join(p.strip() for p in _as_text(text).split("\n\n") if p.strip())
            zf.writestr(fname, f"## {_as_text(chapter_title)}\n\n{body}\n")


def write_separate_zip(path: pathlib.Path, title: str, author: str, story_id: str, results: list) -> None:
    """Write each chapter as a separate .txt file, packed into one .zip."""
    with _atomic_output(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        info = "\n".join(_story_header_lines(title, author, story_id)) + "\n"
        zf.writestr("000_info.txt", info)
        for idx, chapter_title, text in results:
            fname = f"{idx:03d}_{safe_filename(_as_text(chapter_title))}.txt"
            zf.writestr(fname, f"{_as_text(chapter_title)}\n\n{_as_text(text)}\n")


def _clean_meta(meta) -> dict:
    """Copy of `meta` whose string fields are safe for XML-based formats
    (and plain-text joins): every field that ends up joined or escaped is
    coerced to text, so a non-string tag or description from programmatic
    use cannot crash the writers."""
    meta = dict(meta or {}) if isinstance(meta, dict) else {}
    if "description" in meta:
        meta["description"] = _clean_xml_text(_as_text(meta.get("description")))
    if meta.get("tags") is not None:
        tags = meta["tags"]
        if isinstance(tags, str):
            tags = [tags]
        elif not isinstance(tags, (list, tuple)):
            tags = []
        meta["tags"] = [_clean_xml_text(_as_text(tag)) for tag in tags
                        if _clean_xml_text(_as_text(tag))]
    if meta.get("create_date") is not None:
        meta["create_date"] = _as_text(meta["create_date"])
    return meta


def _write_paragraphs(doc, text: str) -> None:
    """Write chapter text into a Word document, keeping the spacing between paragraphs."""
    for para in _clean_xml_text(text).split("\n\n"):
        para = para.strip()
        if not para:
            continue
        p = doc.add_paragraph()
        lines = para.split("\n")
        for i, line in enumerate(lines):
            if i > 0:
                p.add_run().add_break()
            p.add_run(line)


def _docx_picture_size(img_bytes: bytes, max_width: float = 4.0, max_height: float = 6.5):
    """Width and height (in inches) that fit the page: never wider than
    `max_width` and never taller than `max_height`, keeping the aspect ratio.
    A very tall webtoon strip used to be inserted 4 inches wide and dozens of
    inches tall. Return None when the size cannot be read (caller uses a default)."""
    import io

    from docx.shared import Inches

    try:
        from PIL import Image

        with Image.open(io.BytesIO(img_bytes)) as img:
            w, h = img.size
        if w <= 0 or h <= 0:
            return None
        scale = min(max_width / w, max_height / h)
        return Inches(w * scale), Inches(h * scale)
    except Exception:
        return None


def _insert_docx_cover(doc, cover_bytes: bytes) -> None:
    """Insert the cover image at the start of the Word document. A decode/insert failure must not
    break the whole file writing process; the cover is only a nice-to-have."""
    import io

    from docx.shared import Inches

    try:
        size = _docx_picture_size(cover_bytes)
        if size:
            doc.add_picture(io.BytesIO(cover_bytes), width=size[0], height=size[1])
        else:
            doc.add_picture(io.BytesIO(cover_bytes), width=Inches(4))
    except Exception:
        pass


def _insert_docx_images(doc, images: list) -> None:
    """Insert a set of inline images (from inside the chapter text, not the cover)
    at the end of the chapter section being written. Same as the cover: a failure to
    decode 1 image must not break the other images / the whole process,
    so each image is tried one by one and failed ones are simply skipped."""
    import io

    from docx.shared import Inches

    for img_bytes in images or []:
        try:
            size = _docx_picture_size(img_bytes)
            if size:
                doc.add_picture(io.BytesIO(img_bytes), width=size[0], height=size[1])
            else:
                doc.add_picture(io.BytesIO(img_bytes), width=Inches(4))
        except Exception:
            continue


def write_combined_docx(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                         meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None) -> None:
    """Write all the given chapters into one .docx file.
    images_by_idx: optional {chapter_number: [image_bytes, ...]}, inline images
    from inside the chapter text (not the cover), inserted at the end of each chapter.
    """
    from docx import Document

    title, author = _clean_xml_text(title), _clean_xml_text(author)
    meta = _clean_meta(meta)
    images_by_idx = images_by_idx or {}
    doc = Document()
    if cover_bytes:
        _insert_docx_cover(doc, cover_bytes)
    doc.add_heading(title, level=0)
    doc.add_paragraph(f"by {author}")
    if meta.get("tags"):
        doc.add_paragraph(f"Genre: {', '.join(meta['tags'])}")
    if meta.get("description"):
        doc.add_paragraph(meta["description"])
    doc.add_paragraph(f"Source: https://www.wattpad.com/story/{story_id}")

    for idx, chapter_title, text in results:
        doc.add_page_break()
        doc.add_heading(_clean_xml_text(chapter_title), level=1)
        _write_paragraphs(doc, text)
        _insert_docx_images(doc, images_by_idx.get(idx))

    with _atomic_output(path) as tmp:
        doc.save(str(tmp))


def write_separate_docx_zip(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                             meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None) -> None:
    """Write each chapter as a separate .docx file, packed into one .zip."""
    from docx import Document

    title, author = _clean_xml_text(title), _clean_xml_text(author)
    meta = _clean_meta(meta)
    images_by_idx = images_by_idx or {}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)

        info_doc = Document()
        if cover_bytes:
            _insert_docx_cover(info_doc, cover_bytes)
        info_doc.add_heading(title, level=0)
        info_doc.add_paragraph(f"by {author}")
        if meta.get("tags"):
            info_doc.add_paragraph(f"Genre: {', '.join(meta['tags'])}")
        if meta.get("description"):
            info_doc.add_paragraph(meta["description"])
        info_doc.add_paragraph(f"Source: https://www.wattpad.com/story/{story_id}")
        info_file = tmp_path / "000_info.docx"
        info_doc.save(str(info_file))

        chapter_files = [info_file]
        for idx, chapter_title, text in results:
            chapter_title = _clean_xml_text(chapter_title)
            d = Document()
            d.add_heading(chapter_title, level=1)
            _write_paragraphs(d, text)
            _insert_docx_images(d, images_by_idx.get(idx))
            fname = tmp_path / f"{idx:03d}_{safe_filename(chapter_title)}.docx"
            d.save(str(fname))
            chapter_files.append(fname)

        with _atomic_output(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in chapter_files:
                zf.write(f, arcname=f.name)


def _text_to_epub_html(text: str) -> str:
    """Turn chapter text (paragraphs separated by \\n\\n, lines separated by \\n) into HTML that is safe for EPUB."""
    paragraphs = []
    for para in _clean_xml_text(text).split("\n\n"):
        para = para.strip()
        if not para:
            continue
        lines = [html.escape(line) for line in para.split("\n")]
        paragraphs.append(f"<p>{'<br/>'.join(lines)}</p>")
    return "\n".join(paragraphs)


def _clean_epub_language(language) -> str:
    """Return a valid BCP47-ish language tag, or the default "id".

    The CLI validates --lang up front; this guard keeps programmatic calls
    from writing free-form text into dc:language / xml:lang."""
    lang = str(language or "").strip()
    return lang if re.fullmatch(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*", lang) else "id"


def _build_epub_book(title: str, author: str, story_id: str, identifier_suffix: str = None,
                      meta: dict = None, language: str = "id"):
    """
    Create an empty EpubBook object with the standard wattpdl metadata.
    identifier_suffix: optional, used to make a unique EPUB identifier per file
    (e.g. per chapter); without it, every EPUB of the same story would have
    exactly the same identifier, which violates the EPUB spec and can make some
    e-readers (Calibre, Kobo) clash/overwrite each other's entries.
    meta: optional dict {"description", "tags", "create_date"}; if given,
    it is added as standard Dublin Core metadata (description, subject, date)
    so it shows up in the book info on e-readers that support it.
    language: ISO 639-1 language code for EPUB metadata (e.g. "id", "en"). Defaults to
    "id" because wattpdl was originally aimed at Indonesian Wattpad readers, but Wattpad
    also hosts many stories in other languages. If the story is in
    English, set it explicitly via --lang so the EPUB metadata is accurate
    (not just cosmetic: some e-readers use this field for
    text-to-speech and for sorting the bookshelf by language).
    """
    from ebooklib import epub

    title, author = _clean_xml_text(title), _clean_xml_text(author)
    identifier = f"wattpdl-{story_id}" if identifier_suffix is None else f"wattpdl-{story_id}-{identifier_suffix}"
    book = epub.EpubBook()
    book.set_identifier(identifier)
    book.set_title(title)
    book.set_language(_clean_epub_language(language))
    book.add_author(author)

    meta = _clean_meta(meta)
    book.add_metadata("DC", "source", f"https://www.wattpad.com/story/{story_id}")
    if meta.get("description"):
        book.add_metadata("DC", "description", meta["description"])
    for tag in meta.get("tags") or []:
        book.add_metadata("DC", "subject", tag)
    if "completed" in meta:
        book.add_metadata("DC", "subject", "Completed" if meta["completed"] else "Ongoing")
    if meta.get("create_date"):
        book.add_metadata("DC", "date", str(meta["create_date"]))

    return book, epub


def _set_epub_cover(book, epub, cover_bytes: bytes) -> None:
    """Insert the cover image into the EpubBook. An insert failure must not break the
    whole file writing process; the cover is only a nice-to-have."""
    if not cover_bytes:
        return
    try:
        ext, _media_type = _image_extension_and_media_type(cover_bytes)
        book.set_cover(f"cover{ext}", cover_bytes)
    except Exception:
        pass


def _add_epub_inline_images(book, epub, idx: int, images: list) -> str:
    """Register a set of inline images (from inside the chapter text) as
    EpubImage in the book, and return the <img> HTML snippet to insert at the
    end of the chapter content. A failure of 1 image does not break the other images."""
    if not images:
        return ""
    tags = []
    for n, img_bytes in enumerate(images, start=1):
        try:
            ext, media_type = _image_extension_and_media_type(img_bytes)
            file_name = f"images/ch{idx:03d}_img{n:02d}{ext}"
            img_item = epub.EpubImage(
                uid=f"img_{idx}_{n}", file_name=file_name,
                media_type=media_type, content=img_bytes,
            )
            book.add_item(img_item)
            tags.append(f'<img src="{file_name}" alt="image {n}"/>')
        except Exception:
            continue
    return "".join(tags)


def write_combined_epub(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                         meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None,
                         language: str = "id") -> None:
    """Write all the given chapters into one .epub file (one book, many chapters)."""
    meta = _clean_meta(meta)
    title, author = _clean_xml_text(title), _clean_xml_text(author)
    images_by_idx = images_by_idx or {}
    language = _clean_epub_language(language)
    book, epub = _build_epub_book(title, author, story_id, meta=meta, language=language)
    _set_epub_cover(book, epub, cover_bytes)

    intro_body = (
        f"<h1>{html.escape(title)}</h1>"
        f"<p>by {html.escape(author)}</p>"
    )
    if meta.get("tags"):
        intro_body += f"<p>Genre: {html.escape(', '.join(meta['tags']))}</p>"
    if meta.get("description"):
        intro_body += f"<p>{html.escape(meta['description'])}</p>"
    intro_body += f"<p>Source: https://www.wattpad.com/story/{story_id}</p>"

    intro = epub.EpubHtml(title="Info", file_name="000_info.xhtml", lang=language)
    intro.content = intro_body
    book.add_item(intro)

    epub_chapters = [intro]
    for idx, chapter_title, text in results:
        chapter_title = _clean_xml_text(chapter_title)
        c = epub.EpubHtml(title=chapter_title, file_name=f"chap_{idx:03d}.xhtml", lang=language)
        img_html = _add_epub_inline_images(book, epub, idx, images_by_idx.get(idx))
        c.content = f"<h1>{html.escape(chapter_title)}</h1>{_text_to_epub_html(text)}{img_html}"
        book.add_item(c)
        epub_chapters.append(c)

    book.toc = tuple(epub_chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + epub_chapters

    with _atomic_output(path) as tmp:
        epub.write_epub(str(tmp), book)


def write_separate_epub_zip(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                             meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None,
                             language: str = "id") -> None:
    """Write each chapter as a separate .epub file (one chapter per book), packed into one .zip."""
    meta = _clean_meta(meta)
    title, author = _clean_xml_text(title), _clean_xml_text(author)
    images_by_idx = images_by_idx or {}
    language = _clean_epub_language(language)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)

        info_book, epub = _build_epub_book(title, author, story_id, identifier_suffix="info",
                                            meta=meta, language=language)
        _set_epub_cover(info_book, epub, cover_bytes)

        info_body = (
            f"<h1>{html.escape(title)}</h1>"
            f"<p>by {html.escape(author)}</p>"
        )
        if meta.get("tags"):
            info_body += f"<p>Genre: {html.escape(', '.join(meta['tags']))}</p>"
        if meta.get("description"):
            info_body += f"<p>{html.escape(meta['description'])}</p>"
        info_body += f"<p>Source: https://www.wattpad.com/story/{story_id}</p>"

        info_page = epub.EpubHtml(title="Info", file_name="info.xhtml", lang=language)
        info_page.content = info_body
        info_book.add_item(info_page)
        info_book.toc = (info_page,)
        info_book.add_item(epub.EpubNcx())
        info_book.add_item(epub.EpubNav())
        info_book.spine = ["nav", info_page]
        info_file = tmp_path / "000_info.epub"
        epub.write_epub(str(info_file), info_book)

        chapter_files = [info_file]
        for idx, chapter_title, text in results:
            chapter_title = _clean_xml_text(chapter_title)
            chap_book, _ = _build_epub_book(
                f"{title} - {chapter_title}", author, story_id, identifier_suffix=f"ch{idx}",
                meta=meta, language=language
            )
            page = epub.EpubHtml(title=chapter_title, file_name="chapter.xhtml", lang=language)
            img_html = _add_epub_inline_images(chap_book, epub, idx, images_by_idx.get(idx))
            page.content = f"<h1>{html.escape(chapter_title)}</h1>{_text_to_epub_html(text)}{img_html}"
            chap_book.add_item(page)
            chap_book.toc = (page,)
            chap_book.add_item(epub.EpubNcx())
            chap_book.add_item(epub.EpubNav())
            chap_book.spine = ["nav", page]
            fname = tmp_path / f"{idx:03d}_{safe_filename(chapter_title)}.epub"
            epub.write_epub(str(fname), chap_book)
            chapter_files.append(fname)

        with _atomic_output(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in chapter_files:
                zf.write(f, arcname=f.name)


def _pdf_image_flowable(img_bytes: bytes, max_width: float, max_height: float):
    """Make a reportlab flowable from image bytes, scaled proportionally so it
    fits within max_width x max_height. Return None if the image is corrupt/unreadable;
    callers are expected to skip None without crashing."""
    import io

    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image as RLImage

    try:
        reader = ImageReader(io.BytesIO(img_bytes))
        iw, ih = reader.getSize()
        if iw <= 0 or ih <= 0:
            return None
        scale = min(max_width / iw, max_height / ih, 1.0)
        return RLImage(io.BytesIO(img_bytes), width=iw * scale, height=ih * scale)
    except Exception:
        return None


def _pdf_image_flowables(img_bytes: bytes, max_width: float, max_height: float) -> list:
    """Like _pdf_image_flowable, but returns a list. A very tall image (typical for
    webtoon/comic strips) is cut into page-sized slices that keep the full width,
    instead of being shrunk until it is unreadable. Falls back to a single scaled
    image if slicing is not possible. Returns [] for a corrupt image."""
    import io

    try:
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(img_bytes)) as img:
            img.load()
            iw, ih = img.size
            slice_h = int(iw * max_height / max_width) if max_width > 0 else 0
            if iw > 0 and slice_h > 0 and ih > slice_h * 1.25:
                flowables = []
                rgb = img.convert("RGB")
                top = 0
                while top < ih:
                    bottom = min(top + slice_h, ih)
                    buf = io.BytesIO()
                    rgb.crop((0, top, iw, bottom)).save(buf, format="JPEG", quality=90)
                    flowable = _pdf_image_flowable(buf.getvalue(), max_width, max_height)
                    if flowable:
                        flowables.append(flowable)
                    top = bottom
                if flowables:
                    return flowables
    except Exception:
        pass  # fall back to the single-image path below
    single = _pdf_image_flowable(img_bytes, max_width, max_height)
    return [single] if single else []


def _text_to_pdf_flowables(text: str, styles) -> list:
    """Turn chapter text into a list of reportlab Paragraph flowables, keeping the spacing
    between paragraphs & lines. Special characters are escaped so they are not interpreted
    as reportlab mini-markup."""
    from reportlab.platypus import Paragraph, Spacer

    flowables = []
    for para in _as_text(text).split("\n\n"):
        para = para.strip()
        if not para:
            continue
        lines = [html.escape(line) for line in para.split("\n")]
        flowables.append(Paragraph("<br/>".join(lines), styles["BodyText"]))
        flowables.append(Spacer(1, 8))
    return flowables


def _build_pdf_story_intro(title, author, story_id, meta, styles) -> list:
    """Info/intro page section (title, author, genre, synopsis) used
    both in the combined PDF and in the info.pdf file in separate/zip mode."""
    from reportlab.platypus import Paragraph, Spacer

    meta = _clean_meta(meta)
    flowables = [
        Paragraph(html.escape(_as_text(title)), styles["Title"]),
        Paragraph(f"by {html.escape(_as_text(author))}", styles["Normal"]),
        Spacer(1, 8),
    ]
    if meta.get("tags"):
        flowables.append(Paragraph(f"Genre: {html.escape(', '.join(meta['tags']))}", styles["Normal"]))
    if meta.get("description"):
        flowables.append(Paragraph(html.escape(_as_text(meta["description"])), styles["Normal"]))
    flowables.append(Paragraph(f"Source: https://www.wattpad.com/story/{story_id}", styles["Normal"]))
    return flowables


def write_combined_pdf(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                        meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None,
                       pagesize=None, font_size=None) -> None:
    """Write all the given chapters into one .pdf file."""
    from reportlab.lib.pagesizes import A4, A5
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, SimpleDocTemplate

    images_by_idx = images_by_idx or {}
    styles = getSampleStyleSheet()
    page = {"A4": A4, "A5": A5}.get(pagesize, A5)
    if font_size:
        styles["BodyText"].fontSize = font_size
        styles["Normal"].fontSize = font_size
    doc = SimpleDocTemplate(str(path), pagesize=page, title=_as_text(title), author=_as_text(author))
    story = []

    if cover_bytes:
        cover_flowable = _pdf_image_flowable(cover_bytes, doc.width, doc.height * 0.85)
        if cover_flowable:
            story.append(cover_flowable)
            story.append(PageBreak())

    story.extend(_build_pdf_story_intro(title, author, story_id, meta, styles))
    story.append(PageBreak())

    for idx, chapter_title, text in results:
        story.append(_pdf_chapter_heading(chapter_title, styles))
        story.extend(_text_to_pdf_flowables(text, styles))
        for img_bytes in images_by_idx.get(idx) or []:
            story.extend(_pdf_image_flowables(img_bytes, doc.width, doc.height * 0.9))
        story.append(PageBreak())

    with _atomic_output(path) as tmp:
        final_doc = SimpleDocTemplate(str(tmp), pagesize=page, title=_as_text(title), author=_as_text(author))
        final_doc.build(story)


def _pdf_chapter_heading(text: str, styles):
    """Small helper: chapter heading, split into a function so it is easy to reuse
    in both the combined and the separate PDF writers without repeated imports."""
    from reportlab.platypus import Paragraph

    return Paragraph(html.escape(_as_text(text)), styles["Heading1"])


def write_separate_pdf_zip(path: pathlib.Path, title: str, author: str, story_id: str, results: list,
                            meta: dict = None, cover_bytes: bytes = None, images_by_idx: dict = None,
                            pagesize=None, font_size=None) -> None:
    """Write each chapter as a separate .pdf file, packed into one .zip."""
    from reportlab.lib.pagesizes import A4, A5
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate

    images_by_idx = images_by_idx or {}
    styles = getSampleStyleSheet()
    page = {"A4": A4, "A5": A5}.get(pagesize, A5)
    if font_size:
        styles["BodyText"].fontSize = font_size
        styles["Normal"].fontSize = font_size
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)

        info_file = tmp_path / "000_info.pdf"
        info_doc = SimpleDocTemplate(str(info_file), pagesize=page, title=_as_text(title), author=_as_text(author))
        info_story = []
        if cover_bytes:
            cover_flowable = _pdf_image_flowable(cover_bytes, info_doc.width, info_doc.height * 0.85)
            if cover_flowable:
                info_story.append(cover_flowable)
        info_story.extend(_build_pdf_story_intro(title, author, story_id, meta, styles))
        info_doc.build(info_story)

        chapter_files = [info_file]
        for idx, chapter_title, text in results:
            fname = tmp_path / f"{idx:03d}_{safe_filename(_as_text(chapter_title))}.pdf"
            chap_doc = SimpleDocTemplate(str(fname), pagesize=page, title=_as_text(chapter_title), author=_as_text(author))
            chap_story = [_pdf_chapter_heading(chapter_title, styles)]
            chap_story.extend(_text_to_pdf_flowables(text, styles))
            for img_bytes in images_by_idx.get(idx) or []:
                chap_story.extend(_pdf_image_flowables(img_bytes, chap_doc.width, chap_doc.height * 0.9))
            chap_doc.build(chap_story)
            chapter_files.append(fname)

        with _atomic_output(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in chapter_files:
                zf.write(f, arcname=f.name)


def check_pdf_available(console=None) -> None:
    """Make sure the reportlab and Pillow libraries are installed before they are used."""
    try:
        import PIL  # noqa: F401
        import reportlab  # noqa: F401
    except ImportError as e:
        missing = "reportlab" if getattr(e, "name", "PIL") == "reportlab" else "pillow"
        if console:
            console.print(f"[danger]{t('lib.missing', lib=missing)}[/danger]")
            console.print(f"[muted]{t('lib.run')}[/muted] [accent]pip install {missing}[/accent]")
        else:
            print(t("lib.missing_plain", lib=missing))
        sys.exit(1)


def check_format_libraries(file_format: str, console=None) -> None:
    """Make sure the library required by the chosen output format is installed.
    Calls the matching check_*_available() helper, which prints a tidy message
    and exits if the library is missing. Text-based formats (.txt, .md) need nothing."""
    if file_format == "2":
        check_docx_available(console)
    elif file_format == "3":
        check_epub_available(console)
    elif file_format == "5":
        check_pdf_available(console)
