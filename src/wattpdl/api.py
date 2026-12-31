"""
Communication module for the Wattpad public API.
Contains every function that fetches raw data from the internet
(story info & chapter text), with no concern for display or file writing.
"""
import re
import threading
import time
from urllib.parse import quote, urljoin, urlparse

import requests

from .i18n import t

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

# One shared `requests.Session` per thread, so chapter downloads reuse TCP/TLS
# connections instead of a full handshake per request. The downloads can run on
# several threads (--workers), so the session is kept thread-local (sessions are
# not documented as thread-safe). Requests to the same host reuse the pooled
# connection either way; that is where almost all of the time is saved.
_thread_local = threading.local()
_proxy = {"url": None}


def set_proxy(proxy_url) -> None:
    """Route every HTTP request through `proxy_url` (http:// or https://).
    Useful when a network blocks Wattpad; the HTTPS_PROXY environment variable
    works too (requests reads it automatically)."""
    _proxy["url"] = (proxy_url or "").strip() or None


def _http_session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    # Desired proxies for the current --proxy value ({} = let requests use
    # the HTTPS_PROXY/http_proxy environment variables at request time).
    desired = {"http": _proxy["url"], "https": _proxy["url"]} if _proxy["url"] else {}
    if session is None:
        session = requests.Session()
        session.headers.update(HEADERS)
        adapter = requests.adapters.HTTPAdapter(pool_connections=1, pool_maxsize=50)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _thread_local.session = session
    if session.proxies != desired:
        # The session already existed when set_proxy() was called (for
        # example by a library embedding wattpdl): sync it instead of
        # silently keeping the old proxy (or none) for this thread.
        session.proxies.clear()
        session.proxies.update(desired)
    return session

API_HOST = "https://www.wattpad.com"
# Mirror of the same public API. Used as a fallback when the main host keeps
# resetting connections (some networks/WAFs reset one hostname only).
API_FALLBACK_HOST = "https://api.wattpad.com"

STORY_INFO_URL = (
    "https://www.wattpad.com/api/v3/stories/{story_id}"
    "?fields=id,title,description,cover,tags,createDate,completed,"
    "user(name),numParts,parts(id,title)"
)
# Same v3 endpoints on the mirror host, used with the same retry/fallback
# logic as search: a network that resets www.wattpad.com may still reach
# api.wattpad.com (see _get_with_retries).
STORY_INFO_FALLBACK_URL = STORY_INFO_URL.replace(API_HOST, API_FALLBACK_HOST)
CHAPTER_TEXT_URL = "https://www.wattpad.com/apiv2/storytext?id={part_id}"

AUTHOR_STORIES_URL = (
    "https://www.wattpad.com/api/v3/users/{username}/stories"
    "?fields=stories(id,title,numParts,completed)"
)
AUTHOR_STORIES_FALLBACK_URL = AUTHOR_STORIES_URL.replace(API_HOST, API_FALLBACK_HOST)
SEARCH_URL = "https://www.wattpad.com/api/v3/stories"
SEARCH_FALLBACK_URL = f"{API_FALLBACK_HOST}/api/v3/stories"
SEARCH_FIELDS = "stories(id,title,numParts,completed,voteCount,language(id,name),createDate,modifyDate,user(name))"

DELAY_SECONDS = 0.5   # base delay between chapters (do not remove)
MAX_RETRIES = 3       # default chapter download retry count
SEARCH_RETRIES = 3    # search retries for transient connection resets / 5xx
DEFAULT_TIMEOUT = 20  # default HTTP timeout in seconds
MAX_IMAGE_BYTES = 25 * 1024 * 1024  # max size of a downloaded image (cover or inline), 25 MB


RETRYABLE_STATUSES = (429, 500, 502, 503, 504)


def _get_with_retries(url, params=None, timeout=None, attempts=SEARCH_RETRIES, fallback_url=None):
    """GET `url` with retry and backoff on transient failures (connection resets,
    timeouts, 429/5xx), then the same attempts on `fallback_url` (the mirror host)
    when every attempt on the main host failed. Other HTTP errors (for example
    404) are raised immediately, without retrying.

    Return the successful response. If everything failed, raise the last error.
    """
    targets = [url] + ([fallback_url] if fallback_url else [])
    last_error = None
    for target_index, target in enumerate(targets):
        for attempt in range(1, attempts + 1):
            try:
                resp = _http_session().get(target, params=params, timeout=timeout or DEFAULT_TIMEOUT)
                resp.raise_for_status()
                return resp
            except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
                status = getattr(getattr(e, "response", None), "status_code", None)
                if status is not None and status not in RETRYABLE_STATUSES:
                    raise
                last_error = e
                more_tries = attempt < attempts or target_index < len(targets) - 1
                if more_tries:
                    time.sleep(attempt)
    raise last_error


class WattpadAPIError(Exception):
    """Base class for every Wattpad API error that already has a specific message."""


class StoryNotFoundError(WattpadAPIError):
    """Story not found, deleted by its author, or the ID/link is wrong."""


class StoryAccessError(WattpadAPIError):
    """Story exists but cannot be accessed (private/restricted)."""


class AdaptiveRateLimiter:
    """State for the delay between requests, shared by every chapter (and every
    worker in parallel downloads), so the download slows down automatically when
    Wattpad starts returning consecutive rate limits (429) or busy server errors (503),
    then gradually speeds up again once requests succeed. Thread-safe.
    """

    def __init__(self, base_delay: float = DELAY_SECONDS, max_delay: float = 10.0):
        self._lock = threading.Lock()
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._level = 0  # 0 = normal speed, higher means slower

    @property
    def current_delay(self) -> float:
        with self._lock:
            return min(self.max_delay, self.base_delay * (2 ** self._level))

    def report_throttled(self) -> None:
        """Call every time a 429/503 response is received."""
        with self._lock:
            self._level += 1

    def report_success(self) -> None:
        """Call every time a request succeeds, and lower the level gradually (not
        straight to 0, so it does not speed up again right away just because 1 request
        happened to get through while the server is still busy)."""
        with self._lock:
            if self._level > 0:
                self._level -= 1

    def wait(self) -> None:
        time.sleep(self.current_delay)


def extract_story_id(user_input: str) -> str:
    """Accept a full link or a numeric ID, and return only the story ID."""
    user_input = (user_input or "").strip() if isinstance(user_input, str) else ""
    # Case-insensitive: copied links sometimes come with an uppercased
    # scheme/domain or "/Story/" path, which is still the same Wattpad URL.
    match = re.search(r"story/(\d+)", user_input, re.IGNORECASE)
    if match:
        return match.group(1)
    if user_input.isdigit():
        return user_input

    # Wattpad share/mobile per-chapter links (e.g. wattpad.com/1234567-title-part)
    # do not contain "story/" and the number is a chapter (part) ID, not a story ID,
    # so it cannot be used directly here. Give a clear message instead of a generic one.
    chapter_link = re.search(r"wattpad\.com/(\d+)-", user_input, re.IGNORECASE)
    if chapter_link:
        raise ValueError(t("api.chapter_link"))

    raise ValueError(t("api.unrecognized"))


def _raise_specific_http_error(e: requests.HTTPError, context: str = None) -> None:
    """Turn a generic requests.HTTPError into a clear message based on the status code."""
    status = e.response.status_code if e.response is not None else None
    if context is None:
        context = t("api.context_story")
    if status == 404:
        raise StoryNotFoundError(
            t("api.not_found", context=context.capitalize())
        ) from e
    if status in (401, 403):
        raise StoryAccessError(
            t("api.private", context=context.capitalize())
        ) from e
    raise e


def _clean_str(value, fallback: str = "") -> str:
    """Return `value` when it is a non-blank string, else `fallback`.

    API payloads are external input: a null title or a numeric author name
    must degrade to a readable fallback instead of crashing writers that
    expect strings (html.escape(None) raises TypeError, for example)."""
    return value if isinstance(value, str) and value.strip() else fallback


def _clean_int(value, fallback=0):
    """Return `value` when it is a real int (bool excluded), else `fallback`."""
    return value if isinstance(value, int) and not isinstance(value, bool) else fallback


def get_story_info(story_id: str, timeout: int | None = None) -> tuple[str, str, list, dict]:
    """
    Fetch story metadata: title, author, chapter list, and extra metadata.
    The extra metadata (the `meta` dict) is used to enrich .docx/.epub files:
      - cover_url    : URL of the story cover image (or None if there is none)
      - description  : story synopsis/description
      - tags         : list of story genres/tags
      - create_date  : date the story was first created, as-is from the API
      - completed    : True if the story has been marked as finished by its author

    Raise StoryNotFoundError / StoryAccessError with a clear message if the
    story is not found / cannot be accessed, instead of a generic
    requests.HTTPError.
    """
    url = STORY_INFO_URL.format(story_id=story_id)
    try:
        resp = _get_with_retries(url, timeout=timeout,
                                 fallback_url=STORY_INFO_FALLBACK_URL.format(story_id=story_id))
    except requests.HTTPError as e:
        _raise_specific_http_error(e, context=t("api.context_story"))
    data = resp.json()
    if not isinstance(data, dict):
        data = {}
    title = _clean_str(data.get("title"), f"story_{story_id}")
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    author = _clean_str(user.get("name"), "unknown")
    raw_parts = data.get("parts") if isinstance(data.get("parts"), list) else []
    parts = []
    for raw_part in raw_parts:
        if not isinstance(raw_part, dict) or "id" not in raw_part:
            continue  # a part without an ID can never be downloaded; skip it
        part = dict(raw_part)
        part["title"] = _clean_str(part.get("title"), f"Chapter {len(parts) + 1}")
        parts.append(part)
    raw_tags = data.get("tags") if isinstance(data.get("tags"), (list, tuple)) else []
    meta = {
        "cover_url": _clean_str(data.get("cover")) or None,
        "description": _clean_str(data.get("description")).strip(),
        "tags": [t for t in raw_tags if isinstance(t, str) and t],
        "create_date": _clean_str(data.get("createDate")),
        "modify_date": _clean_str(data.get("modifyDate")),
        "completed": bool(data.get("completed", False)),
        "num_parts": _clean_int(data.get("numParts"), None),
    }
    return title, author, parts, meta


def search_stories(query: str, timeout: int | None = None, limit: int = 10) -> list:
    """
    Search Wattpad public API (v3 stories endpoint).
    Return a list of dicts: [{"id": str, "title": str, "num_parts": int, "completed": bool, "author": str}, ...]

    Used by the `--search "<query>"` feature (issue: search fanfics and
    download several by index). `limit` is clamped to 1-100 (Wattpad
    serves at most 100 results per request). The result order is
    Wattpad's relevance order, the same as when searching on the website;
    the titles are shown as-is.
    """
    query = (query or "").strip()
    if not query:
        return []
    limit = max(1, min(int(limit), 100))
    resp = _get_with_retries(
        SEARCH_URL,
        params={"query": query, "fields": SEARCH_FIELDS, "limit": limit},
        timeout=timeout,
        fallback_url=SEARCH_FALLBACK_URL,
    )
    data = resp.json()
    raw_stories = data.get("stories") if isinstance(data, dict) and isinstance(data.get("stories"), list) else []
    stories = []
    for s in raw_stories:
        if not isinstance(s, dict) or s.get("id") is None:
            continue
        s_user = s.get("user") if isinstance(s.get("user"), dict) else {}
        s_lang = s.get("language") if isinstance(s.get("language"), dict) else {}
        stories.append({
            "id": str(s.get("id")),
            "title": _clean_str(s.get("title"), f"story_{s.get('id')}"),
            "num_parts": _clean_int(s.get("numParts")),
            "completed": bool(s.get("completed", False)),
            "author": _clean_str(s_user.get("name"), "unknown"),
            "votes": _clean_int(s.get("voteCount")),
            "language": _clean_str(s_lang.get("name")),
            "create_date": _clean_str(s.get("createDate")),
            "modify_date": _clean_str(s.get("modifyDate")),
        })
    return stories


def get_author_stories(username: str, timeout: int | None = None) -> list:
    """
    Fetch the list of stories published by a Wattpad author.
    Return a list of dicts: [{"id": str, "title": str, "num_parts": int, "completed": bool}, ...]

    Used by the `--user <username>` feature (download all or selected stories
    from one author at once, without looking up IDs one by one).
    """
    quoted_username = quote(str(username), safe="")
    url = AUTHOR_STORIES_URL.format(username=quoted_username)
    try:
        resp = _get_with_retries(url, timeout=timeout,
                                 fallback_url=AUTHOR_STORIES_FALLBACK_URL.format(username=quoted_username))
    except requests.HTTPError as e:
        _raise_specific_http_error(e, context=t("api.context_author"))
    data = resp.json()
    raw_stories = data.get("stories") if isinstance(data, dict) and isinstance(data.get("stories"), list) else []
    return [
        {
            "id": str(s.get("id")),
            "title": _clean_str(s.get("title"), f"story_{s.get('id')}"),
            "num_parts": _clean_int(s.get("numParts")),
            "completed": bool(s.get("completed", False)),
        }
        for s in raw_stories
        if isinstance(s, dict) and s.get("id") is not None
    ]


def _is_private_host(host) -> bool:
    """True when `host` resolves to anything other than a globally routable,
    non-multicast address (loopback, RFC1918, link-local like the cloud
    metadata endpoint 169.254.169.254, CGNAT 100.64.0.0/10, unspecified,
    reserved). Used to stop inline-image fetches, whose URLs come from
    story HTML, from being aimed at internal networks."""
    import ipaddress
    import socket

    host = (host or "").strip().rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        addrinfos = socket.getaddrinfo(host, None)
    except OSError:
        # DNS failed; the request will fail anyway, no need to block it here
        return False
    for info in addrinfos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return True
        if ip.is_multicast or not ip.is_global:
            return True
    return False


MAX_IMAGE_REDIRECTS = 5  # image hosts redirect a few times (CDN, http -> https), not more


def download_image(image_url: str, timeout: int | None = None) -> bytes | None:
    """Download 1 image (used for inline images inside a chapter, and for the
    story cover). A failure must not break the whole process, images are only
    extras, so always return None on failure and never raise an exception.

    Redirects are followed manually and every hop is checked again: with
    requests' automatic redirects, a public image URL could redirect to a
    private address (cloud metadata, localhost) after the first check,
    which defeats the private-host guard.
    """
    if not image_url or not isinstance(image_url, str):
        return None
    try:
        url = image_url
        for _hop in range(MAX_IMAGE_REDIRECTS + 1):
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                return None
            if _is_private_host(parsed.hostname):
                return None
            resp = _http_session().get(
                url,
                timeout=timeout or DEFAULT_TIMEOUT,
                stream=True,
                allow_redirects=False,
            )
            status = getattr(resp, "status_code", 200)
            redirecting = getattr(resp, "is_redirect", status in (301, 302, 303, 307, 308))
            try:
                if redirecting:
                    location = (getattr(resp, "headers", None) or {}).get("Location")
                    if not location:
                        return None
                    url = urljoin(url, location)
                    continue
                resp.raise_for_status()
                chunks, total = [], 0
                for chunk in resp.iter_content(chunk_size=65536):
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        return None
                    chunks.append(chunk)
                return b"".join(chunks)
            finally:
                close = getattr(resp, "close", None)
                if close is not None:
                    try:
                        close()
                    except Exception:
                        pass
        return None  # redirect loop or chain too long
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        # A malformed URL from story HTML (for example a bad IPv6 literal)
        # makes urlparse raise ValueError; images are extras, so any failure
        # here is still just "no image", never a crashed chapter download.
        return None


def download_cover_image(cover_url: str, timeout: int | None = None) -> bytes | None:
    """Download the story cover image. Used to embed the cover in .docx/.epub files.
    Same contract as download_image: a failure must not stop the story download,
    return None on failure instead of raising. Kept as a separate name for
    backwards compatibility.
    """
    return download_image(cover_url, timeout=timeout)


def get_chapter_html(
    part_id: int,
    retries: int = MAX_RETRIES,
    on_retry=None,
    rate_limiter: AdaptiveRateLimiter | None = None,
    timeout: int | None = None,
) -> str:
    """
    Download the chapter text HTML with automatic retry.
    on_retry: optional callback called with (attempt, retries, wait, error)
    every time an attempt fails, used by the CLI to show a warning message
    without this module needing to know about `rich`/console.
    rate_limiter: optional, if given then 429/503 responses report
    themselves to the rate limiter so the delay between chapters slows down automatically.
    """
    if retries < 1:
        raise ValueError("retries must be >= 1")

    url = CHAPTER_TEXT_URL.format(part_id=part_id)
    session = _http_session()
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=timeout or DEFAULT_TIMEOUT)
            resp.raise_for_status()
            content_type = (getattr(resp, "headers", None) or {}).get("content-type", "")
            if "charset=" not in content_type.lower():
                # Without a charset in the header requests falls back to
                # ISO-8859-1 for text/*, which mangles UTF-8 chapter text
                # (accents, emoji). Wattpad serves UTF-8.
                resp.encoding = "utf-8"
            if rate_limiter:
                rate_limiter.report_success()
            return resp.text
        except requests.RequestException as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if rate_limiter and status in (429, 503):
                rate_limiter.report_throttled()
            if attempt == retries:
                if status in (404, 401, 403):
                    _raise_specific_http_error(e, context=t("api.context_chapter"))
                raise
            wait = attempt * 2
            if on_retry:
                on_retry(attempt, retries, wait, e)
            time.sleep(wait)


_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_ATTR_RES = [
    re.compile(rf'(?<![\w-]){attr}\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
    for attr in ("src", "data-src", "data-original")
]


def extract_chapter_images(html: str) -> list:
    """Find all inline image URLs (<img> tags) inside the HTML of 1 chapter, in
    the order they appear in the text. Used by the inline image download
    feature (not just the cover) for .docx/.epub/.pdf.
    """
    # Be liberal about the input type: programmatic callers may pass bytes
    # or a non-string placeholder. The regex is text-only, so normalize first
    # instead of raising TypeError.
    if isinstance(html, bytes):
        html = html.decode("utf-8", "ignore")
    elif not isinstance(html, str):
        html = ""
    urls = []
    for tag in _IMG_TAG_RE.findall(html):
        for attr_re in _IMG_ATTR_RES:  # src first, then lazy-load attributes
            m = attr_re.search(tag)
            if not m:
                continue
            url = m.group(1).strip()
            if url.startswith("//"):
                url = "https:" + url
            if url.lower().startswith(("http://", "https://")):
                urls.append(url)
                break
    # Keep the first occurrence order but download each image only once,
    # even if the same image is embedded several times in one chapter.
    return list(dict.fromkeys(urls))
