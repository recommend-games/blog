#!/usr/bin/env python3
"""
Append Internet Archive (Wayback) links next to external markdown links in
posts (content/posts/*/index.md).

Preserves originals and adds:
[🗄️](https://web.archive.org/web/<YYYYMMDD>/<encoded-url>), where YYYYMMDD is
the post's publication date (front matter `date`): the Wayback Machine
redirects to the snapshot closest to that date, so readers see the page as it
was when the post linked it. A link is added only if the Wayback Machine has a
snapshot of the URL; links to x.com are archived under their twitter.com
address when only that has one.

Archive links already in a post without a date (web.archive.org/web/<url>)
get the post's date too.

Skips: fenced code blocks, image links, web.archive.org, our own sites
(*.recommend.games, analysisparalysis.games, riemannhypothesis.blog) and the
hosts in SKIP_HOSTS.
Idempotent: does not add a second 🗄️ if already present after the link.
Needs network access to web.archive.org.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

# Hostnames we treat as stable / first-party (no archive companion).
SKIP_HOST_SUFFIXES = (".recommend.games",)
SKIP_HOSTS = frozenset(
    {
        "localhost",
        "127.0.0.1",
        "boardgamegeek.com",
        "www.boardgamegeek.com",
        "recommend.games",
        "www.recommend.games",
        "analysisparalysis.games",
        "www.analysisparalysis.games",
        "riemannhypothesis.blog",
        "github.com",
        "www.github.com",
        "gitlab.com",
        "www.gitlab.com",
        "de.wikipedia.org",
        "en.wikipedia.org",
    }
)

MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\((https?://[^)\s]+)\)")


UNDATED_ARCHIVE_RE = re.compile(r"\]\(https://web\.archive\.org/web/(?=https?://)")
POST_DATE_RE = re.compile(r"^date:\s*['\"]?(\d{4})-(\d{2})-(\d{2})", re.MULTILINE)


def wayback_wrap(url: str, timestamp: str) -> str:
    return f"https://web.archive.org/web/{timestamp}/" + quote(
        url, safe=":/=?#[]@!$&'()*+,;"
    )


_snapshot_cache: dict[str, bool] = {}


def has_snapshot(url: str) -> bool:
    """Whether the Wayback Machine holds a successful snapshot of the URL."""
    if url in _snapshot_cache:
        return _snapshot_cache[url]
    query = "https://web.archive.org/cdx/search/cdx?" + urlencode(
        {"url": url, "output": "json", "filter": "statuscode:200", "limit": "1"}
    )
    request = urllib.request.Request(query, headers={"User-Agent": "add-wayback-links"})
    # The Wayback Machine refuses connections for a while after many quick
    # requests, so space them out and back off generously when refused.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                found = len(json.load(response)) > 1
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(60 * (attempt + 1))
    time.sleep(2)
    _snapshot_cache[url] = found
    return found


def archived_url(url: str) -> str | None:
    """The URL to archive-link: the URL itself, or for an x.com link its
    twitter.com address, whichever has a snapshot; None if neither has."""
    candidates = [url]
    if urlparse(url).hostname == "x.com":
        candidates.insert(0, "https://twitter.com" + url[len("https://x.com") :])
    return next((c for c in candidates if has_snapshot(c)), None)


def should_skip(url: str) -> bool:
    if "web.archive.org" in url:
        return True
    host = (urlparse(url).hostname or "").lower()
    if host in SKIP_HOSTS:
        return True
    return any(host.endswith(sfx) for sfx in SKIP_HOST_SUFFIXES)


def already_has_archive_after(text: str, closing_paren_idx: int) -> bool:
    """Check text right after `)` of the markdown link."""
    rest = text[closing_paren_idx + 1 : closing_paren_idx + 48].lstrip()
    return rest.startswith("[🗄️](")


def process_outside_code(segment: str, timestamp: str) -> tuple[str, int, int]:
    """Add archive links to the segment and date its undated ones.

    Returns the new segment, the number of links added and the number of
    existing links dated."""
    out = []
    last = 0
    replacements = 0
    for m in MD_LINK_RE.finditer(segment):
        url = m.group(2)
        start, end = m.span()
        out.append(segment[last:start])
        out.append(segment[start:end])
        if not should_skip(url) and not already_has_archive_after(segment, end - 1):
            target = archived_url(url)
            if target:
                out.append(f" [🗄️]({wayback_wrap(target, timestamp)})")
                replacements += 1
        last = end
    out.append(segment[last:])
    dated_text, dated = UNDATED_ARCHIVE_RE.subn(
        f"](https://web.archive.org/web/{timestamp}/", "".join(out)
    )
    return dated_text, replacements, dated


def split_code_fences(text: str) -> list[tuple[bool, str]]:
    """Returns list of (is_code, chunk) alternating."""
    fence_re = re.compile(r"^```[^\n]*\n.*?^```", re.MULTILINE | re.DOTALL)
    parts: list[tuple[bool, str]] = []
    pos = 0
    for m in fence_re.finditer(text):
        if m.start() > pos:
            parts.append((False, text[pos : m.start()]))
        parts.append((True, m.group(0)))
        pos = m.end()
    if pos < len(text):
        parts.append((False, text[pos:]))
    return parts


def process_file(path: Path) -> tuple[int, int]:
    """Returns the number of archive links added and of existing ones dated."""
    raw = path.read_text(encoding="utf-8")
    date = POST_DATE_RE.search(raw)
    if not date:
        sys.exit(f"{path}: no date in the front matter")
    timestamp = "".join(date.groups())
    total_added = total_dated = 0
    new_chunks = []
    for is_code, chunk in split_code_fences(raw):
        if is_code:
            new_chunks.append(chunk)
            continue
        chunk2, added, dated = process_outside_code(chunk, timestamp)
        total_added += added
        total_dated += dated
        new_chunks.append(chunk2)
    new_raw = "".join(new_chunks)
    if new_raw != raw:
        path.write_text(new_raw, encoding="utf-8")
    return total_added, total_dated


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    posts = root / "content" / "posts"
    if not posts.is_dir():
        print("content/posts/ not found", file=sys.stderr)
        sys.exit(1)
    grand_added = grand_dated = 0
    for md in sorted(posts.glob("*/index.md")):
        added, dated = process_file(md)
        if added or dated:
            print(f"{md.relative_to(root)}: +{added} archive link(s), {dated} dated")
            grand_added += added
            grand_dated += dated
    print(
        f"Done. {grand_added} archive link(s) added, {grand_dated} existing "
        "one(s) dated."
    )


if __name__ == "__main__":
    main()
