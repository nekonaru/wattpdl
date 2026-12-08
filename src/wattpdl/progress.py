"""
Resume/progress module: saves the chapters that were already downloaded successfully for
a story, so that if the process stops midway (hangs, connection
lost, terminal closed), running again with the same story will
continue from the last successful chapter instead of starting over.

Stored per story in ~/.wattpdl/progress/:
  - <story_id>.jsonl : append-only journal, one chapter per line (current format).
    Appending one line is O(1), while rewriting a whole JSON object per
    chapter was O(n) per save (about 1 GB of writes for 400 chapters).
  - <story_id>.json  : legacy single-object format, still read for old sessions.
"""
import json
import pathlib
import threading

PROGRESS_DIR = pathlib.Path.home() / ".wattpdl" / "progress"


def _progress_path(story_id: str) -> pathlib.Path:
    return PROGRESS_DIR / f"{story_id}.json"


def _journal_path(story_id: str) -> pathlib.Path:
    return PROGRESS_DIR / f"{story_id}.jsonl"


def load_progress(story_id: str) -> dict:
    """
    Return the chapters already saved for this story:
    {part_id (str): {"title": ..., "text": ...}}
    Empty if there has never been any progress or the files are corrupt.
    Reads the legacy .json object first, then the journal (newer entries win).
    """
    data = {}
    path = _progress_path(story_id)
    if path.exists():
        try:
            legacy = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            legacy = None
        if isinstance(legacy, dict):
            data.update(legacy)

    journal = _journal_path(story_id)
    if journal.exists():
        try:
            lines = journal.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                part_id = entry.pop("id")
            except Exception:
                # A partially written line (crash mid-write) or garbage is skipped.
                continue
            data[str(part_id)] = entry
    return data


def _append_journal(story_id: str, part_id, title: str, text: str) -> None:
    """Append one chapter to the journal in a single write (O(1)).
    Best-effort: a full disk or a read-only folder must not make a
    successfully downloaded chapter count as failed."""
    try:
        PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"id": str(part_id), "title": title, "text": text}, ensure_ascii=False) + "\n"
        with open(_journal_path(story_id), "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def save_chapter_progress(story_id: str, part_id, title: str, text: str) -> None:
    """Save one chapter that was just downloaded successfully.
    Standalone function for compatibility & simple use; for many chapters in a
    row use `ProgressStore` below, which also keeps the state in memory."""
    _append_journal(story_id, part_id, title, text)


def clear_progress(story_id: str) -> None:
    """Delete this story's progress files (called after all chapters were downloaded successfully).
    A failing delete must not fail the download that just succeeded."""
    for path in (_progress_path(story_id), _journal_path(story_id)):
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass


class ProgressStore:
    """Hold one story's progress in memory for the duration of one download session.

    Used by `cli.download_chapters()` so each chapter that finishes
    downloading only appends one line to the journal (O(1)) instead of
    rewriting the whole file, which is much lighter for stories with
    hundreds/thousands of chapters. Thread-safe (uses a lock), so it is safe to
    call from several parallel download workers at once.
    """

    def __init__(self, story_id: str):
        self.story_id = story_id
        self._lock = threading.Lock()
        self._data = load_progress(story_id)

    def has(self, part_id) -> bool:
        return str(part_id) in self._data

    def get(self, part_id):
        return self._data.get(str(part_id))

    def mark_done(self, part_id, title: str, text: str) -> None:
        with self._lock:
            self._data[str(part_id)] = {"title": title, "text": text}
            _append_journal(self.story_id, part_id, title, text)

    def clear(self) -> None:
        with self._lock:
            self._data = {}
            clear_progress(self.story_id)
