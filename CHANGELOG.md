# Changelog

All notable changes to this project are documented in this file. The format follows the release notes; see [CHANGELOG.id.md](CHANGELOG.id.md) for the Bahasa Indonesia version.

## v2.12.0

A robustness release: watch mode and dry runs now behave exactly as documented, and unusual local data or story content can no longer crash a download.

### Bug fixes

- **`--watch --dry-run` is a real dry run.** Watch called the downloader without the dry-run flag, so it downloaded and wrote files anyway. The flag is now forwarded, the cover is not fetched, writer-library checks are skipped, and the save folder is not created.
- **Watch and interactive paths now forward every relevant flag.** `--watch` honors `--filename`; interactive mode forwards `--lang`, `--no-cache` and `--skip-existing`; and `run_interactive()` no longer crashes when started without an arguments namespace.
- **Conflicting or ignored flag combinations are rejected up front.** `--watch` without `--id`, `--watch --info`, `--watch-notify-json` without `--watch`, `--watch --skip-existing` and `--update-library --skip-existing` now fail with a clear message. `--watch-interval` and `--watch-max-iterations` are validated only when `--watch` is active, so an unused watch flag can no longer fail an unrelated command.
- **Local state files tolerate a UTF-8 BOM.** Config, library, history, update cache, metadata cache and the progress journal are read as `utf-8-sig`, so a file saved by Windows Notepad no longer reads as empty and loses its state.
- **Corrupt or mistyped local state is normalized instead of crashing.** Wrong-typed titles, chapter counts, formats and timestamps in the library and history fall back to safe defaults; metadata cache entries whose parts lack an id are treated as a cache miss; and cache or progress entries that cannot be serialized are skipped.
- **Bad image URLs and malformed chapter parts fail one item, not the whole run.** A non-string or malformed image URL from chapter HTML returns "no image" instead of raising, image extraction accepts bytes and non-string input, and a chapter part without an id is recorded as a failed chapter while the rest still download.
- **Output writers accept unusual metadata.** Numeric titles or authors, missing chapter text, and tags, descriptions or dates with wrong types no longer crash the txt, md or pdf writers, and mode 4 file names fall back to `Chapter N` when a title is missing.
- **Malformed Rich markup in story titles, errors or paths no longer crashes output.** The shared console falls back to plain rendering when markup parsing fails, and the free-form search query is escaped before it reaches the spinner status.
- **Folder and identifier edge cases are handled cleanly.** An unusable default Downloads folder, or an output path that exists as a regular file, prints a clear message and falls back instead of tracebacking; `extract_story_id` rejects `None` and other non-string input with the normal "unrecognized link or ID" error.
- **Pre-release versions no longer compare as newer than the final release.** `2.12.0rc1` now parses as `(2, 12, 0)` instead of `(2, 12, 1)`, so it cannot rank above final `2.12.0` in update checks.

### Improvements

- **Batch dry runs (`--user`, `--search`, `--file`) no longer save remembered preferences**, matching the single-story, watch and update flows, which already wrote nothing during a dry run.
- **The test suite grew from 468 to 544 tests**, with regression coverage for every fix above, permanent English/Indonesian i18n key and placeholder parity checks, and 87% coverage.

## v2.11.0

Diagnostics and link parsing fixes, plus a full output matrix check.

### Bug fixes

- **`--doctor` no longer reports a network failure when its probe story is gone.** The check used one hardcoded story; if it is ever deleted, both hosts answer 404 and doctor said the API was unreachable. A 404 now counts as "API reachable" (the status is shown), and a reachable host with zero visible chapters is no longer marked failed either.
- **Wattpad links are recognized regardless of case.** `HTTPS://WWW.WATTPAD.COM/STORY/123-title` and `/Story/` paths used to be rejected as unrecognized. Both now parse, and an uppercased per-chapter link gets the specific "this is a chapter, not a story page" hint.

### Improvements

- **Output matrix verified.** All 5 formats (txt, docx, epub, md, pdf) in all 4 modes, with inline images, were downloaded and every resulting file was validated (zip integrity, XML well-formedness, DOCX readability, PDF header): 20 of 20 combinations produced valid output.

## v2.10.0

Small consistency fixes between what the CLI says, shows, and keeps on disk.

### Bug fixes

- **`--json` help text lists every command that supports it.** `--help` still said `--json` only worked with `--library` and `--check-updates`, although `--search`, `--history` and `--author-info` accept it too.
- **The `--library` table order matches `--library --json`.** The table showed stories in insertion order while the JSON output was sorted; both are sorted now.

### Improvements

- **Expired metadata cache entries are pruned.** `~/.wattpdl/cache` kept one JSON file per story ever fetched. Entries older than the 5-minute TTL are now deleted on the next cache save, so the folder stays bounded.

## v2.9.0

Clean exits and reliable text decoding.

### Bug Fixes

- **Piping output into a program that quits early exits cleanly.** `wattpdl --history --json | head` (or a pager closed early) used to end with an "Exception ignored while flushing sys.stdout" traceback and exit code 120. The CLI now flushes quietly and points stdout at the null device when the reader is gone, so the process exits cleanly on every path.
- **Chapter text without a charset header is decoded as UTF-8.** requests falls back to ISO-8859-1 for `text/*` responses without a charset, which mangles accents and emoji. Wattpad serves UTF-8, and an explicit charset in the header is still respected.

## v2.8.0

Input hygiene and cached-state consistency.

### Bug fixes

- **Control characters no longer abort DOCX and EPUB downloads.** A chapter text or title containing a control character (for example from an `&#11;` entity) made the whole file write fail with a `ValueError` from lxml, losing the entire download. Chapter text is cleaned in `html_to_text` (for every format), and the DOCX/EPUB writers clean titles and metadata as well; tabs and newlines are kept.
- **A `--file` list saved with a BOM is read correctly.** Windows Notepad writes a UTF-8 BOM, which used to stick to the first line and made a numeric ID like `9794224` fail to parse. The list is now read as `utf-8-sig`.
- **Cached stories get the same "no chapters" check as fresh ones.** The metadata cache bypassed it, so a story with zero accessible chapters could exit with an error on a fresh run but write an empty output file on a cached one. Both paths now exit with the same message, while `--info` still shows metadata for such a story.
- **`--proxy` must include a host.** `--proxy http://` passed the old scheme-only check and failed later inside requests with `InvalidProxyURL`; it is now rejected up front with the normal validation message.

## v2.7.0

Library-safe behavior and quieter failure paths.

### Bug fixes

- **Importing wattpdl no longer reconfigures your streams.** Used as a library, `import wattpdl.cli` switched the host application's stdout/stderr to UTF-8 as a side effect. The legacy-Windows UTF-8 console setup now runs only from `main()`, so the CLI behaves the same while embedding wattpdl leaves the host's streams untouched.
- **An unwritable config folder no longer crashes a finished download.** Saving the remembered preferences (last folder and format) is best-effort now: a warning is printed instead of an `OSError` traceback after a successful download. An explicit `--config-set` still fails visibly, with a message and exit code 1.

## v2.6.0

Network safety and clean interruption handling.

### Bug fixes

- **Image downloads stay on public hosts across redirects.** The private-host guard only checked the original image URL, while the HTTP client followed redirects automatically, so a public URL that redirects to a private address (cloud metadata, localhost) was fetched anyway. Redirects are now followed manually, every hop is re-checked (HTTP/HTTPS only, at most 5 hops), and the response is closed properly.
- **Ctrl+C exits cleanly.** Interrupting a download used to print a Python traceback. It now prints a short "stopped, finished chapters are saved" message and exits with code 130; chapters that finished are already in the resume journal, so running the same story again continues where it stopped.
- **A failed `--report` write exits with a clear message.** A report path that cannot be written (read-only folder, parent is a file, disk full) used to end the run with a traceback; it now prints the path and the OS error and exits with code 1.

## v2.5.0

CLI flags and API payloads are now treated as inputs to validate and normalize, not as guaranteed-clean data.

### Bug fixes

- **Interactive mode honors the flags given at startup.** `--mode` now pre-selects the mode prompt, `--format` (including multi-format lists) skips the format prompt, `--chapters`/`--chapter` are passed to the chapter selection instead of being ignored, and `--include-images`, `--workers` above 1, and `--no-cover` are honored instead of being silently re-asked or dropped. Without flags, the prompts behave exactly as before.
- **Malformed API payloads degrade instead of crashing.** A null `user`, `title`, or `parts`, a string `tags` value (which used to arrive as single-character tags), parts without IDs, and string `author`/`language` objects in search results are now normalized or skipped with safe fallbacks.
- **Stories with the same title no longer overwrite each other in a batch.** The first story keeps the plain title file name; later different stories with the same title get a story-ID suffix (for example `Same_Title_102.txt`).
- **`--lang` must be a language code.** Values like `id`, `en`, and `en-US` are accepted; free-form text is rejected up front, and the EPUB writers fall back to `id` for programmatic calls instead of writing an invalid `dc:language`.
- **A `~/` save folder from config is expanded.** A `save_dir` such as `~/Books` set via `--config-set` now resolves against the home folder, like `--output-dir` already did, instead of creating a literal `~` folder.

## v2.4.0

Batch and watch resilience: partial failures no longer look like success or stop the rest of the run.

### Bug fixes

- **Mirror fallback now covers story and author info.** Search already retried on the mirror API host (`api.wattpad.com`) when the main host kept resetting, but story info and author story lists did not, so the same network still failed before a download could start. All three now retry and fall back; a 404 still fails immediately on the main host.
- **`--watch` retries an incomplete cycle.** When a cycle finished with some chapters failed, watch recorded the new chapter count anyway and then waited for a future chapter, leaving the partial file in place indefinitely. It now retries the missing chapters on the next check (reusing the resume cache), and only settles once a cycle completes.
- **One bad story no longer aborts a search batch.** `--search --select` used the single-story fetch that exits the process, so the first deleted or unreachable result stopped every story after it. Search now uses the same tolerant fetch as `--user` and `--file`, reports the failed story, and continues.
- **Batch summaries count partial downloads honestly.** A story whose download finished with failed chapters used to count as downloaded in `--user`, `--file`, and `--search` summaries, and as updated in `--update-library`. These now count it as failed (the per-story report file was already accurate).
- **Separate EPUB chapters carry the story metadata.** In zip mode each chapter `.epub` now gets the same description, tags, and completed/ongoing subject as the info book, instead of bare metadata.
- **`--chapters` and `--chapter` outside their modes are rejected.** `--mode 2 --chapters 1` used to silently download every chapter. The flags now require `--mode 3` and `--mode 4` respectively, so a mistyped selection fails fast instead of downloading the wrong thing.

### Improvements

- **Repeated IDs in a `--file` list are downloaded once.** The same story listed twice (for example once as an ID and once as a link) is deduplicated, keeping first occurrence order.
- **Local state files are written atomically.** Config, library, history, the metadata cache, and the update-check cache now write to a temporary file and rename it into place, so an interruption mid-write keeps the previous good content.

## v2.3.0

Deep hardening pass over the existing features: no new commands, fewer silent failures and crashes.

### Bug fixes

- **The cover is fetched for multi-format downloads.** With `--format txt,epub` the cover used to be skipped because only the first format was checked, so the `.epub` landed without a cover. The cover is now fetched whenever any requested format embeds one (`.docx`, `.epub`, `.pdf`).
- **Block HTML no longer glues words together.** Text inside `<div>`, `<li>`, headings and similar block elements used to be concatenated with no separator (`HelloWorld`), and a `</script >` closing tag with a space leaked its content. Block elements now become paragraph breaks, list items become `- ` lines, and non-breaking spaces become plain spaces.
- **Corrupt local files degrade instead of crashing.** A resume journal entry without text, a string timestamp in the metadata or update cache, a non-string `save_dir` in the config, and non-object library/history entries are now ignored or replaced with defaults instead of raising `TypeError`/`AttributeError` mid-download.
- **Argument validation applies to every command.** `--doctor`, `--config-set`, `--history` and the other standalone commands used to skip validation, so an invalid `--config-set` item crashed with a traceback and conflicting flags such as `--doctor --id 1` were silently ignored. Validation now runs first for all of them, `--workers 0` is rejected up front in batch flows too, and `--json` is accepted for `--history` and `--author-info` as documented.

### Improvements

- **Resumed chapters keep their inline images.** The resume journal now stores each chapter's image URLs (not the bytes), so a resumed or `--watch` cycle reuses the cached text and re-fetches only the images instead of silently producing an imageless chapter.
- **`--proxy` applies everywhere.** The proxy now also covers the PyPI update check, and calling `set_proxy()` after a session exists updates that session instead of leaving the old proxy in place.

## v2.2.0

Output fidelity fixes for the existing formats.

### Bug fixes

- **EPUB images carry their real media type.** Inline images and the cover used to be stored as `image/jpeg` with a `.jpg` name even when the bytes were PNG, which strict readers can reject or render wrong. The format is now detected (PNG, JPEG, GIF, WebP, BMP, TIFF) and the file name and media type match.
- **Script and style content is stripped from chapter text.** `<script>`/`<style>` blocks used to leave their JavaScript/CSS text inside the downloaded chapter; only the tags were removed. Now the whole block is dropped, so `.txt`, `.md`, `.docx`, `.epub` and `.pdf` output contains only the story text.
- **Duplicate inline images are downloaded once.** If a chapter embeds the same image URL several times, it is fetched and embedded once.

### Improvements

- **DOCX images are scaled to the page.** Images are capped at 4 inches wide and 6.5 inches tall (aspect ratio kept), instead of a fixed width that could make a tall webtoon strip dozens of inches tall in Word.

## v2.1.0

Faster resume writes and cheaper watch cycles.

### Improvements

- **Append-only resume journal.** Progress is now appended one chapter per line (`~/.wattpdl/progress/<id>.jsonl`) instead of rewriting the whole JSON file after every chapter. For a 400-chapter story that is 0.16s instead of 5.4s and 4.8 MB of writes instead of about 1 GB. Old `.json` progress files are still read, so existing resumes keep working.
- **Watch cycles only fetch new chapters.** `--watch` now keeps the resume cache after a successful cycle, so the next re-download reuses every chapter it already has and only requests the new ones. The output file is still written in full.
- **`--report` is always written.** When `--report` is given, the file (JSON or CSV) is written even if nothing was downloaded, so scripts can rely on it.

## v2.0.4

### New features

- **`--proxy URL`** routes every request through an HTTP(S) proxy, for networks that block Wattpad (`HTTPS_PROXY` still works too).

### Improvements

- **`--doctor` checks both API hosts.** It now reports `www.wattpad.com` and `api.wattpad.com` separately, and prints a hint (browser/curl check, `--proxy`) when the API cannot be reached.
- **Troubleshooting entry** for `Connection reset by peer` in both READMEs.

## v2.0.3

### Bug fixes

- **Search falls back to the mirror API host.** If `www.wattpad.com` keeps resetting the connection after every retry, `--search` retries the same query on `api.wattpad.com` (the same public API, verified for search, story info, author lists, and chapter text). This targets networks or WAFs that reset one hostname only.
- **Search errors now point to `--doctor`**, which checks API connectivity, dependencies, folders, and preferences in one command.

## v2.0.2

### Bug fixes

- **Search now retries transient connection resets.** `--search` used to fail immediately on a dropped connection (for example `ConnectionResetError(104)`) or an HTTP 429/5xx. It now retries up to 3 times with a short backoff, matching the download path. A genuine 404 still fails immediately. Reported in #21.

## v2.0.1

Audit and smoothness pass over existing features. No new commands.

### Improvements

- **Faster library checks.** `--check-updates` and `--update-library` now probe up to four stories concurrently (order preserved), instead of waiting for each request serially.
- **Fewer config writes.** Batch flows write preferences once per run instead of once per story.
- **No network call before argument validation.** Invalid commands now fail immediately, without a PyPI update check first.
- **Honest dry-run summary.** Batch dry runs say "Simulation: N stories ready to download", not "downloaded".
- **Test hygiene.** Direct-download tests now isolate `config.json`; the owner's real preferences are no longer touched by the test suite.

## v2.0.0

Architecture, config schema, supply chain, and the end of Python 3.9 support.

### Breaking changes

- **Python 3.9 is no longer supported.** Minimum is now Python 3.10 (`requires-python >=3.10`; CI tests 3.10 to 3.13). Python 3.9 reached end of life in 2025.
- **Config schema v2.** `~/.wattpdl/config.json` now carries `"version": 2`. Older config files are migrated automatically on read; manual scripts that wrote the file should include the version.

### Improvements

- **`app.py` split into a `flows/` package.** `common.py`, `download.py`, `single.py`, `batch.py`, `library.py`, and `tooling.py` each own one part of the CLI; `app.py` is now a thin facade. No command behavior changed. Test coverage is 84%.
- **Supply chain.** Added a hashed dependency snapshot (`requirements.lock.txt`, generated with `pip-compile --generate-hashes`) and a CycloneDX SBOM (`sbom.json`). Pre-commit now runs a local secret scanner over staged files.

## v1.12.0

Search filters, JSON discovery, download history, PDF/EPUB options, and a fix for the broken author endpoint.

### New features

- **Search filters.** `--search-status completed|ongoing`, `--search-min-chapters N`, `--search-sort votes|chapters|title` and `--search-language NAME` filter and sort results client-side (Wattpad's search API ignores those parameters). `--search --json` prints the results as JSON.
- **Author info.** `--author-info USER` lists an author's stories with chapter totals, without downloading. `--author-info --json` prints JSON.
- **Download history.** Successful downloads are recorded in `~/.wattpdl/history.json`; `--history` and `--history --json` show them. `--no-library` skips both library and history recording.
- **PDF layout.** `--pdf-pagesize A4|A5` and `--pdf-font-size N` (6-24) control the generated PDFs.
- **EPUB metadata.** The source story URL and Completed/Ongoing status are now written as Dublin Core metadata.
- **Watch for scripts.** `--watch-notify-json` prints one JSON line per new chapter; `--watch-max-iterations N` is now documented and exposed.

### Bug fixes

- **Author downloads work again.** The Wattpad endpoint used by `--user` was `/users/{username}/stories/published`, which returns 404 for every real author. It is now `/users/{username}/stories`, verified live; `--user` and `--author-info` both use it.
- **`--author-info` no longer crashes on a 404** from a deleted or private author; it shows a clear message instead.

## v1.11.0

Multi-format output, download reports, CLI tooling, and an audit round that raised test coverage.

### New features

- **Several formats from one download.** `--format txt,epub` or `--format all` writes every requested output from the same downloaded chapters. In mode 2 each format gets its own zip.
- **Download report.** `--report PATH.json` or `.csv` records story ID, title, mode, formats, chapter counts, timing, and output paths for every download in the run.
- **Preference commands.** `--config` shows saved preferences; `--config-set file_format=epub` changes one.
- **Doctor.** `--doctor` checks dependency imports, data folders, preferences, and Wattpad API connectivity in one command.
- **Shell completion.** `--completion bash|zsh|fish|powershell` prints a completion script for wattpdl flags.
- **Quiet / verbose.** `--quiet` suppresses normal output for cron; `--verbose` prints the active options.

### Improvements

- **Atomic output files.** Writers now write to a temporary file in the target folder and rename it into place, so a crash or write error never leaves a half-written result.
- **Test coverage raised** from 69% to 82% (307 tests), with an 80% floor enforced in CI.

## v1.10.0

Batch downloads from a file and custom file names, plus an audit round.

### New features

- **Batch from file.** `--file PATH` downloads every story listed in a file, one ID or link per line (`#` for comments), in mode 1 or 2. A failing story is skipped and reported at the end instead of aborting the rest.
- **Custom file name.** `--filename "My Series - Book 1"` overrides the output base name for single-story downloads (`--id`).

### Bug fixes

- **Long multibyte titles no longer overflow the file name limit.** `safe_filename` now caps by UTF-8 bytes (100 bytes, not 100 characters), so CJK and other multibyte titles cannot exceed the 255-byte limit on Linux/macOS.
- **Batch runs no longer stop on a deleted or private story.** `--user` now skips a story that cannot be fetched (with a warning) and continues with the rest, like `--update-library` already did. A failure summary is printed at the end.
- **A full or read-only disk no longer fails a chapter.** Resume progress writes are now best-effort; the chapter still counts as downloaded.
- **Saved preferences with an unknown file format fall back to `txt`** instead of passing through as-is.
- **HTTP connection pooling now fits the full worker count** (50 instead of 10), so large `--workers` values reuse connections.

## v1.9.0

Search results are paged, 10 at a time.

### New features

- **Search paging.** `--search` results are shown 10 per page; type `n` for the next page and `p` for the previous one. Indices are global across pages, so story #13 is opened with `13` no matter which page is on screen, and `--select` accepts the same global numbers in non-interactive mode.
- **`--search-limit N`** controls how many results are fetched (default 40, max 100). Popular queries no longer stop at the top 10.

## v1.8.1

### Bug fixes

- **--output-dir now applies in interactive mode.** Typing Enter at the save-folder prompt saves into the folder passed via `--output-dir`; previously the flag was silently ignored in interactive mode and the saved config default was used instead.

## v1.8.0

Search Wattpad stories and download fanfics by index.

### New features

- **Search stories.** `--search "<query>"` lists the matching stories by index (title, author, chapter count, status) using Wattpad's public search. Without `--select`, you are asked which indices to download (a range like `1-8,10`, or `all`). For scripting, pass them directly: `--search "query" --select 1-8,10 --mode 1`. Modes 1 and 2 only, like `--user`.

## v1.7.0

Library management, story info, and HTTP tuning for power users, plus a security hardening pass.

### New features

- **Library management.** `--library` lists every story recorded as fully downloaded; `--library-forget <id>` stops tracking one story.
- **`--update-library`.** Re-downloads every recorded story that has new chapters on Wattpad in one command; resume progress is kept, so only the new chapters are fetched.
- **`--check-updates` and `--library --json`.** Both commands print machine-readable JSON for scripting and automation.
- **`wattpdl --info --id <id>`.** Shows a story's details (author, chapter count, status, genre, description) without downloading.
- **`--retries N` and `--timeout N`.** Control the HTTP retry count per chapter (default 3, max 10) and the timeout of every HTTP request (default 20 seconds).
- **`--dry-run`.** Simulates a download: prints the target file, how many chapters are selected, and how many would be reused from the resume cache, without writing anything.

### Bug fixes

- **Legacy Windows consoles no longer crash.** Stdout and stderr are reconfigured to UTF-8 at startup with a lossy fallback; previously the banner and step markers raised UnicodeEncodeError on a cp1252 console.
- **Inline images cannot reach internal networks.** Downloads from non-globally-routable hosts (loopback, private ranges, link-local including the cloud metadata endpoint, CGNAT) are rejected, the scheme must be http/https, and images are capped at 25 MB.
- **Corrupt cache files no longer crash the tool.** The library, progress, config, metadata-cache and update-check loaders now require a JSON object at the top level and treat anything else as missing.
- **Stricter argument validation.** `--user` only accepts valid Wattpad usernames, `--watch-interval` must be at least 1 second, `--retries` at most 10, and `--json` is rejected outside `--library`/`--check-updates`.

### Improvements

- **CI/CD hardened.** GitHub Actions pinned to commit SHAs, token permissions reduced to `contents: read` (publish keeps only `id-token: write`), pip-audit added to CI, coverage floor 65%, Dependabot for pip and GitHub Actions, branch protection on `main` with required checks, and the test matrix runs on Python 3.9 to 3.12.

## v1.6.0

Connection pooling for faster downloads, Pillow is now a declared dependency, and an internal cleanup.

### Improvements

- **Connection pooling.** HTTP requests now reuse TCP/TLS connections per thread instead of a fresh handshake per chapter, which speeds up long downloads, especially with `--workers`.
- **Pillow is now a declared dependency.** It was already used for PDF image processing but only arrived transitively through reportlab; `pip install wattpdl` now guarantees it.
- **Clearer chapter errors.** A chapter that is deleted or restricted (404/403 when fetching its text) now shows the same clear message style as the story-level errors.
- **Internal cleanup.** Shared HTTP session, deduplicated helpers, and tidied modules. Command-line behavior is unchanged.

### Bug fixes

- **Python 3.9 installs no longer pull a broken reportlab.** reportlab 5 declares Python 3.9 support in its metadata but fails to import on 3.9; installs on Python 3.9 are now pinned to reportlab 4.x.

## v1.5.0

WattPDL now speaks English by default and ships with fully bilingual English and Indonesian documentation.

### New features

- **English and Indonesian CLI.** Menus, prompts, tables, progress, warnings, error messages, and `--help` are now fully translatable via `--ui-lang en|id`. English is the new default, and the choice is remembered.
- **More ways to set the language.** The `WATTPDL_LANG` environment variable and the `ui_lang` value in `~/.wattpdl/config.json`. Priority: `--ui-lang`, then `WATTPDL_LANG`, then config, then `en`.
- **Bilingual documentation.** `README.md` and `CONTRIBUTING.md` are now in English, with Indonesian versions in `README.id.md` and `CONTRIBUTING.id.md`.

### Breaking changes

- **The default display language is now English.** Run `wattpdl --ui-lang id` once to switch back to Indonesian; the choice is remembered afterwards.
- **Labels inside generated files are now English.** `oleh` became `by`, and `Sumber` became `Source:` in `.txt`, `.md`, `.docx`, `.epub`, and `.pdf`. Files you already downloaded are not changed.
- **Default file names changed.** Mode 3 now produces `Story_Title_selected.<ext>` (was `_pilihan`), and an empty title falls back to `wattpad_story` (was `cerita_wattpad`). If you use `--skip-existing` with mode 3, those stories will be downloaded once more under the new name.

### Improvements

- **New i18n module.** `i18n.py` is a pure, dependency-free dictionary, and all user-facing text goes through `t("key")`; a test makes sure both languages always have the same keys and placeholders.
- **Docs synced with the code.** All 5 formats (`.txt`, `.docx`, `.epub`, `.md`, `.pdf`), the full argument table, and the output structure (including `.pdf`) are now documented accurately.
- **Code comments translated to English**, and em dashes were removed from code and docs.
- **21 new tests** for language resolution, translations, and translated error messages, for a total of **154 tests**, all passing on Python 3.9 to 3.12.

## v1.4.0

Parallel downloads, adaptive rate limiting, a PDF format, inline images, author downloads, update detection, and watch mode.

### New features

- **Parallel downloads.** `--workers N` downloads several chapters at once, which speeds up long stories significantly. The default stays 1, sequential and safest.
- **Adaptive rate limit.** The delay between chapters slows down automatically when Wattpad starts limiting requests (429) or reports the server as busy (503), then speeds up again gradually. Especially useful together with `--workers`.
- **PDF format.** A fifth format, `.pdf` (via `reportlab`). Cover and inline images are supported in PDF too.
- **Inline images.** `--include-images` downloads and embeds the images inside chapter text (not just the cover) into `.docx`, `.epub`, and `.pdf`. Very tall webtoon/comic strips are sliced across PDF pages so they stay readable.
- **Download by author.** `--user <username>` lists an author's stories and downloads all of them (`--user-select all`) or a selection (`--user-select 1,3,5-8`).
- **New chapter detection.** `--check-updates` reports ongoing stories you have downloaded (tracked in `~/.wattpdl/library.json`) that already have new chapters.
- **Watch mode.** `--watch` monitors one story continuously (interval via `--watch-interval`, default 1800 seconds) and re-downloads as soon as a new chapter appears. Stop it with Ctrl+C.
- **Short metadata cache.** Story info is cached for 5 minutes, so repeated runs for the same story do not always hit the Wattpad API. Disable it with `--no-cache`.
- **Automatic update check.** Tells you at startup when a newer wattpdl version is on PyPI (at most once a day, never disturbs the main process if it fails). Disable it with `--no-update-check`.
- **Specific error messages.** Deleted or wrong-ID stories (404) are now told apart from private or restricted ones (403).
- **`--version`.** Prints the installed wattpdl version from the terminal.

### Improvements

- **Progress store.** Progress is read once per session and kept in memory instead of re-reading the whole file per chapter (previously O(n squared)); thread-safe for parallel downloads.
- **43 new tests** for all of the above (rate limiter, PDF, inline images, `--user`, `--check-updates`, `--watch`, cache, updater), for a total of **127 tests**, all passing.
- **Verified in a clean virtualenv**, not just the development environment, so no dependency is missed.

## v1.3.0

Non-interactive mode, automatic resume, and specific chapter selection.

### New features

- **Non-interactive mode.** Set `--id` and wattpdl runs without any prompt at all, ideal for cron jobs, other scripts, or CI. Without `--id`, it stays interactive as usual.
- **Automatic resume.** If a download stops midway (connection lost, terminal closed, laptop shut down), running again with the same story continues from the last succeeded chapter instead of starting over. Progress is stored per story in `~/.wattpdl/progress/`.
- **Specific chapter selection.** Two new modes: `--mode 3` picks several chapters (`--chapters 1,3,5-8`) into one combined file, and `--mode 4` downloads a single chapter (`--chapter 5`).
- **Markdown format.** A fourth format, `.md`; the available formats are now `.txt`, `.docx`, `.epub`, `.md`.
- **Saved preferences.** The save folder and output format are remembered in `~/.wattpdl/config.json`, so you don't have to fill them in every time (override anytime via `--output-dir`/`--format`).
- **`--skip-existing`.** Skips output files that already exist instead of overwriting them, handy for scheduled bulk downloads.
- **`--no-cover`.** Turns off cover embedding into `.docx`/`.epub` when you don't need it.

### Bug fixes

- **Crash on Python 3.9.** A `bytes | None` annotation (Python 3.10+ syntax) broke import on 3.9 even though the project claims 3.9+ support; changed to `Optional[bytes]`.
- **CLI freeze on wrong chapter ranges.** `--chapters 1-500000000` (or a typo with extra zeros) now truncates the range to the actual chapter count before iterating.
- **"File name too long" crash.** Mode 4 combined the story title and chapter title into one file name, which could exceed OS limits and crash at the last second; file names are now truncated to a safe length with graceful fallback handling.
- **Windows reserved device names.** Chapter titles that are a single word like `Con`, `Aux`, `Nul`, or `Com1` are prefixed automatically so they can be saved on Windows.

### Improvements

- **Regression tests for all four fixes**, for a total of **82 tests**, all passing on Python 3.9 to 3.12.

## v1.2.1

Bug fixes from a full audit, plus project structure cleanup.

### Bug fixes

- **Connection failures no longer dump raw tracebacks.** Network errors (drop/timeout) now show a clear error message.
- **Duplicate EPUB identifiers.** Zip-per-chapter mode used to produce all EPUBs with the exact same identifier (breaking the EPUB spec); each file now gets a unique identifier.
- **Silent empty chapters.** A chapter retried with `retries=0` used to be stored empty without a word; now a clear error is raised.
- **Save folder fallback failure.** The fallback to the default folder is now handled too when the default folder itself cannot be created (for example a read-only home directory).
- **Chapter links not recognized.** Wattpad per-chapter share links now get a specific message ("this is a chapter link, not a story link").

### Improvements

- **Removed 7 legacy files** in the repo root (`api.py`, `cli.py`, `writers.py`, etc.), leftovers from before the `src/wattpdl/` restructure that made CI fail to collect tests.
- **README tidied.** ASCII art banner removed.
- **8 new tests** covering the five fixes above, for a total of **62 tests**, all passing on Python 3.9 to 3.12.
- **CI matrix no longer fail-fast**, so every Python version runs to completion even if one fails.

## v1.2.0

Support for the EPUB format.

### New features

- **EPUB format.** Download stories directly as ebooks, complete with an automatic table of contents per chapter. Open them in Google Play Books, Apple Books, Calibre, or any ebook reader app.

All download modes (combined, separate/zip, several chapters, single chapter) now support three formats: `.txt`, `.docx`, and `.epub`.

## v1.1.0

Resume, saved config, non-interactive mode, and the first release on PyPI.

### New features

- **Automatic resume.** Succeeded chapters are not downloaded again when the process stops midway.
- **Saved config.** The last save folder and file format are reused automatically in the next session.
- **Non-interactive mode.** Runs from command line arguments for scripting and automation.
- **Now on PyPI.** `pip install wattpdl`, then run `wattpdl` from any terminal.

### Improvements

- **src layout.** Code restructured to `src/wattpdl/` (standard Python packaging) so it can be published to PyPI.

## v1.0.0

First WattPDL release, the Wattpad Story Downloader.

### New features

- **4 download modes.** All chapters in one file, all chapters separate (`.zip`), several chapters, or one chapter.
- **2 output formats.** Plain `.txt` or `.docx`.
- **Interactive progress bar** with percentage and estimated time remaining.
- **Auto-retry.** Failed chapters are retried up to 3 times before being skipped.
- **No login.** Public Wattpad endpoint, no account needed.

### Improvements

- **Modular code.** Split into `api.py`, `writers.py`, and `cli.py` so it is easier to develop further.
- **Quality.** 29 unit tests (pytest), automatic linting via `ruff`, and CI (GitHub Actions) on every push and PR.
