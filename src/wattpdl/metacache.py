"""
Short-term story metadata cache module (TTL of a few minutes).

Used so that when the user runs wattpdl several times in a row
for the same story in a short time (e.g. trying out a few
mode/format choices before actually downloading, or an automation script that
calls wattpdl many times for the same story), there is no need to fetch the Wattpad
API again each time; the previous fetch result that is still fresh is enough.

NOT used for long-term purposes (that is the job of the `library` module);
the TTL is deliberately short so story info (chapter count, etc.) stays accurate
if anything does change on Wattpad.
"""
import json
import pathlib
import time

from .stateio import write_text_atomic

CACHE_DIR = pathlib.Path.home() / ".wattpdl" / "cache"
TTL_SECONDS = 300  # 5 minutes


def _cache_path(story_id: str) -> pathlib.Path:
    return CACHE_DIR / f"{story_id}.json"


def get_cached_story(story_id: str):
    """Return (title, author, parts, meta) from the cache if still fresh
    (TTL_SECONDS not yet passed), None if absent/expired/corrupt."""
    path = _cache_path(story_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    cached_at = data.get("cached_at", 0)
    # A corrupt/hand-edited timestamp (for example a string) must read as a
    # cache miss, not crash with TypeError on the subtraction below.
    if not isinstance(cached_at, (int, float)) or isinstance(cached_at, bool):
        return None
    if time.time() - cached_at > TTL_SECONDS:
        return None
    title, author = data.get("title"), data.get("author")
    parts, meta = data.get("parts"), data.get("meta")
    if not (isinstance(title, str) and isinstance(author, str)
            and isinstance(parts, list) and isinstance(meta, dict)):
        return None
    # Every part must be a dict with an id: the download loop indexes
    # part["id"] outside its per-chapter error handling, so a corrupt cached
    # entry would crash the whole run instead of being refetched.
    if not all(isinstance(part, dict) and "id" in part for part in parts):
        return None
    return title, author, parts, meta


def _prune_expired() -> None:
    """Delete cache files older than the TTL (judged by mtime, which is cheap
    to read) so ~/.wattpdl/cache does not grow forever with one file per story
    ever fetched. Best-effort: an entry that cannot be removed is skipped."""
    try:
        now = time.time()
        for path in CACHE_DIR.glob("*.json"):
            try:
                if now - path.stat().st_mtime > TTL_SECONDS:
                    path.unlink()
            except OSError:
                continue
    except OSError:
        pass


def save_story_cache(story_id: str, title: str, author: str, parts: list, meta: dict) -> None:
    """Save the story info fetch result to the cache. A write failure (disk full,
    no permission, etc.) must not disturb the main flow; the cache is only an
    optimization, not an essential part."""
    _prune_expired()
    try:
        payload = json.dumps(
            {"cached_at": time.time(), "title": title, "author": author, "parts": parts, "meta": meta},
            ensure_ascii=False,
        )
    except (TypeError, ValueError):
        # Unserializable parts/meta (from programmatic use) must not disturb
        # the main flow: the cache is only an optimization.
        return
    try:
        write_text_atomic(_cache_path(story_id), payload)
    except OSError:
        pass
