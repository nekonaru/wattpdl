"""
Update check module: compare the installed wattpdl version with the latest
version on PyPI. The result is cached on disk so PyPI is not checked
every time the app runs, only once per CHECK_INTERVAL.

Important principle: a failed update check (no internet, PyPI down, etc.)
must NEVER disturb the main application. Every function here
swallows its own errors and returns None on failure.
"""
import json
import pathlib
import re
import time

from . import __version__
from .stateio import write_text_atomic

PYPI_URL = "https://pypi.org/pypi/wattpdl/json"
CACHE_FILE = pathlib.Path.home() / ".wattpdl" / "update_check.json"
CHECK_INTERVAL = 24 * 3600  # re-check PyPI at most once a day


def _parse_version(v: str) -> tuple:
    """Turn a version string ('1.10.2', or '2.12.0rc1') into a tuple of
    numbers so the order can be compared correctly (not a string
    comparison, which is wrong for cases such as '1.9' vs '1.10'). Only the
    leading digits of each dot component are used: '0rc1' is 0, not 01, so
    a pre-release suffix can never make a version compare as NEWER than the
    final release of the same number."""
    parts = []
    for component in str(v or "").split("."):
        match = re.match(r"\s*(\d+)", component)
        parts.append(int(match.group(1)) if match else 0)
    return tuple(parts)


def _load_cache() -> dict:
    if not CACHE_FILE.exists():
        return {}
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def _save_cache(data: dict) -> None:
    try:
        write_text_atomic(CACHE_FILE, json.dumps(data))
    except OSError:
        pass


def check_for_update(force: bool = False):
    """
    Return the latest version string if a PyPI version newer than the
    installed one exists, None if already the latest / the check failed / still within the
    cache interval. Never raises an exception.
    """
    cache = _load_cache()
    now = time.time()
    checked_at = cache.get("checked_at")
    fresh = (isinstance(checked_at, (int, float)) and not isinstance(checked_at, bool)
             and now - checked_at < CHECK_INTERVAL)
    if not force and fresh:
        latest = cache.get("latest_version")
    else:
        try:
            # Go through the shared api session so a --proxy / HTTPS_PROXY
            # setting applies to the update check too, not just to Wattpad.
            from .api import _http_session

            resp = _http_session().get(PYPI_URL, timeout=5)
            resp.raise_for_status()
            latest = resp.json().get("info", {}).get("version")
        except Exception:
            return None
        _save_cache({"checked_at": now, "latest_version": latest})

    if not isinstance(latest, str) or not latest:
        return None
    if _parse_version(latest) > _parse_version(__version__):
        return latest
    return None
