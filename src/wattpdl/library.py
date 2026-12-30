"""
"Library" module, which records stories that were fully downloaded (all
chapters, via mode 1/2), along with the chapter count at that time. Used
by the `--check-updates` feature: compare the chapter count recorded
here with the current chapter count on Wattpad, so the user knows which
ongoing stories have new chapters without opening them one by one.

Deliberately separate from `progress` (which handles resuming a download that is
running/stopped) and `metacache` (a short-term cache of a few minutes);
the data here is meant to last a long time (until the user downloads that story again).
"""
import json
import pathlib
import time

from .stateio import write_text_atomic

LIBRARY_FILE = pathlib.Path.home() / ".wattpdl" / "library.json"
HISTORY_FILE = pathlib.Path.home() / ".wattpdl" / "history.json"


def load_history() -> list:
    """Return the most recent downloads first: [{story_id, title, formats, chapters, at}, ...]."""
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    # Drop entries that are not objects: one corrupt row must not crash
    # --history (which calls .get on every entry) for the rest. Wrongly typed
    # fields are normalized the same way: a hand-edited int title crashes the
    # rich table, and non-string formats break the ", ".join in run_history.
    cleaned_entries = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        entry = dict(entry)
        if "title" in entry and not isinstance(entry["title"], str):
            entry["title"] = "?"
        if "chapters" in entry and not (isinstance(entry["chapters"], int)
                                        and not isinstance(entry["chapters"], bool)):
            entry["chapters"] = 0
        if "formats" in entry:
            formats = entry["formats"]
            entry["formats"] = [f for f in formats if isinstance(f, str)] \
                if isinstance(formats, list) else []
        if "at" in entry and not isinstance(entry["at"], str):
            entry["at"] = ""
        if "story_id" in entry and not isinstance(entry["story_id"], str):
            entry["story_id"] = str(entry["story_id"])
        cleaned_entries.append(entry)
    return cleaned_entries


def record_download(story_id: str, title: str, formats: list, chapters: int) -> None:
    """Append one download to the local history (best-effort, never fail a download)."""
    try:
        history = load_history()
        history.insert(0, {
            "story_id": str(story_id), "title": title, "formats": list(formats),
            "chapters": chapters, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        write_text_atomic(HISTORY_FILE, json.dumps(history[:500], ensure_ascii=False, indent=2))
    except OSError:
        pass


def load_library() -> dict:
    """Return every recorded story: {story_id: {"title", "num_parts"}}."""
    if not LIBRARY_FILE.exists():
        return {}
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    # Keep only object entries: --library/--check-updates call .get on each
    # value, so a hand-edited string entry would otherwise crash them.
    # Wrongly typed fields are normalized too: a non-string title crashes
    # the rich table (add_row), and a string num_parts crashes the
    # int comparison in --check-updates / --update-library.
    cleaned = {}
    for sid, entry in data.items():
        if not isinstance(entry, dict):
            continue
        entry = dict(entry)
        if "title" in entry and not isinstance(entry["title"], str):
            entry["title"] = str(sid)
        if "num_parts" in entry and not (isinstance(entry["num_parts"], int)
                                          and not isinstance(entry["num_parts"], bool)):
            entry["num_parts"] = 0
        cleaned[sid] = entry
    return cleaned


def remember_story(story_id: str, title: str, num_parts: int) -> None:
    """Record/update 1 story in the library, called after that story was
    fully downloaded (mode 1/2, with no failed chapters)."""
    library = load_library()
    library[str(story_id)] = {"title": title, "num_parts": num_parts}
    try:
        write_text_atomic(LIBRARY_FILE, json.dumps(library, ensure_ascii=False, indent=2))
    except OSError:
        pass


def forget_story(story_id) -> bool:
    """Remove 1 story from the library, so --check-updates / --update-library
    stop tracking it. Return True if the story was present, False otherwise."""
    library = load_library()
    if str(story_id) not in library:
        return False
    library.pop(str(story_id))
    try:
        write_text_atomic(LIBRARY_FILE, json.dumps(library, ensure_ascii=False, indent=2))
    except OSError:
        return False
    return True
