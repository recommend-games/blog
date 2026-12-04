"""Pull all posts and video pages from the Shut Up & Sit Down WordPress site.

The site blocks its REST API (``/wp-json/``), so this reads the public RSS feeds,
which page through the whole archive:

* ``/feed/``: regular posts (written reviews, news, ...)
* ``/feed/?post_type=videos``: the site's page for each of its videos

The feed content of a video page doesn't include the video itself, so each video
page is fetched once to read the embedded YouTube ID. Those IDs are cached in
the output file and not fetched again on later runs.

Writes the parsed items, including their content HTML, to
``data/wordpress/<site>/posts.jl``.
"""

import argparse
import itertools
import json
import logging
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse

from synthetic_control import web

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent

DEFAULT_SITE = "https://www.shutupandsitdown.com"
POST_TYPES = ("post", "videos")
NAMESPACES = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "slash": "http://purl.org/rss/1.0/modules/slash/",
}

YOUTUBE_ID_RE = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=|shorts/|v/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)
VIDEO_CONTAINER_RE = re.compile(
    r'class="video-container".{0,2000}?'
    r"youtube(?:-nocookie)?\.com/embed/([A-Za-z0-9_-]{11})",
    re.DOTALL,
)
ARTICLE_RE = re.compile(r"<article\b.*?</article>", re.DOTALL)
META_CATEGORY_RE = re.compile(r'<span class="meta-category">(.*?)</span>', re.DOTALL)
LINK_TEXT_RE = re.compile(r"<a\b[^>]*>(.*?)</a>", re.DOTALL)
HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def html_to_text(html: str) -> str:
    return WHITESPACE_RE.sub(" ", unescape(HTML_TAG_RE.sub(" ", html))).strip()


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def fetch_category_slugs(site: str) -> set[str]:
    """Slugs of all post categories, from the site's sitemaps."""

    index = web.get(f"{site}/sitemaps.xml").decode("utf-8")
    slugs = set()
    for sitemap_url in re.findall(r"<loc>([^<]+)</loc>", index):
        if "category-sitemap" not in sitemap_url:
            continue
        sitemap = web.get(unescape(sitemap_url)).decode("utf-8")
        for url in re.findall(r"<loc>([^<]+)</loc>", sitemap):
            path = urlparse(unescape(url)).path.rstrip("/")
            if "/category/" in path:
                slugs.add(path.rsplit("/", 1)[-1])
    LOGGER.info("Found %d post categories: %s", len(slugs), sorted(slugs))
    return slugs


def fetch_feed_pages(site: str, post_type: str, delay: float) -> Iterator[bytes]:
    params = {} if post_type == "post" else {"post_type": post_type}
    for page in itertools.count(1):
        url = f"{site}/feed/?{urlencode({**params, 'paged': page})}"
        try:
            body = web.get(url)
        except HTTPError as exc:
            if exc.code == 404:  # past the last page
                return
            raise
        LOGGER.info("Fetched <%s>", url)
        yield body
        time.sleep(delay)


def parse_item(
    item: ET.Element,
    post_type: str,
    category_slugs: set[str],
) -> dict[str, Any]:
    # Don't infer the post type from the GUID: WordPress never updates GUIDs, and
    # older video pages were converted from regular posts.
    guid = urlparse(item.findtext("guid") or "")
    query = parse_qs(guid.query)
    post_id = int(query["p"][0]) if "p" in query else None

    content = item.findtext("content:encoded", default="", namespaces=NAMESPACES)
    terms = [unescape(term.text or "").strip() for term in item.findall("category")]
    if post_type == "post":
        # The feed lists a post's categories first, then its tags
        num_categories = 0
        while (
            num_categories < len(terms)
            and slugify(terms[num_categories]) in category_slugs
        ):
            num_categories += 1
        categories, tags = terms[:num_categories], terms[num_categories:]
    else:
        # Video categories are a separate taxonomy the feed doesn't list, but the
        # content starts with a meta block that links them.
        categories = [
            html_to_text(link)
            for block in META_CATEGORY_RE.findall(content)
            for link in LINK_TEXT_RE.findall(block)
        ]
        tags = terms

    published_at = parsedate_to_datetime(item.findtext("pubDate") or "")
    comment_count = item.findtext("slash:comments", namespaces=NAMESPACES)

    return {
        "post_type": post_type,
        "post_id": post_id,
        "url": (item.findtext("link") or "").strip(),
        "published_at": published_at.astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "title": unescape(item.findtext("title") or "").strip(),
        "author": unescape(
            item.findtext("dc:creator", default="", namespaces=NAMESPACES)
        ).strip(),
        "categories": categories,
        "tags": tags,
        "comment_count": int(comment_count) if comment_count else None,
        "excerpt": html_to_text(item.findtext("description") or ""),
        "content_youtube_ids": _unique(YOUTUBE_ID_RE.findall(content)),
        "content_html": content,
    }


def parse_feed(
    body: bytes,
    post_type: str,
    category_slugs: set[str],
) -> list[dict[str, Any]]:
    channel = ET.fromstring(body).find("channel")
    if channel is None:
        return []
    return [
        parse_item(item, post_type, category_slugs)
        for item in channel.findall("item")
    ]


def fetch_page_youtube_ids(url: str) -> list[str]:
    """YouTube IDs embedded in a video page: its main video, else any in the article."""

    html = web.get(url).decode("utf-8", errors="replace")
    if match := VIDEO_CONTAINER_RE.search(html):
        return [match.group(1)]
    article = ARTICLE_RE.search(html)
    return _unique(YOUTUBE_ID_RE.findall(article.group(0) if article else ""))


def _load_page_cache(path: Path) -> dict[str, list[str]]:
    if not path.is_file():
        return {}
    with path.open() as file:
        items = (json.loads(line) for line in file)
        return {
            item["url"]: item["page_youtube_ids"]
            for item in items
            if item.get("page_youtube_ids") is not None
        }


def pull_site(
    site: str,
    output_dir: Path,
    *,
    delay: float = 1.0,
    fetch_pages: bool = True,
) -> Path:
    site = site.rstrip("/")
    site_dir = output_dir / slugify(urlparse(site).netloc.removeprefix("www."))
    site_dir.mkdir(parents=True, exist_ok=True)
    output_path = site_dir / "posts.jl"
    page_cache = _load_page_cache(output_path)
    LOGGER.info("Loaded %d cached video pages from <%s>", len(page_cache), output_path)

    category_slugs = fetch_category_slugs(site)

    items = []
    for post_type in POST_TYPES:
        for body in fetch_feed_pages(site, post_type, delay):
            items.extend(parse_feed(body, post_type, category_slugs))
        LOGGER.info("Parsed %d items so far (after <%s>)", len(items), post_type)

    for item in items:
        item["page_youtube_ids"] = None
        if item["post_type"] != "videos":
            continue
        if item["url"] in page_cache:
            item["page_youtube_ids"] = page_cache[item["url"]]
        elif fetch_pages:
            try:
                item["page_youtube_ids"] = fetch_page_youtube_ids(item["url"])
            except HTTPError as exc:
                LOGGER.warning("Could not fetch <%s>: %s", item["url"], exc)
                continue
            LOGGER.info(
                "Video page <%s>: %s", item["url"], item["page_youtube_ids"] or "-"
            )
            time.sleep(delay)

    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with output_path.open("w") as file:
        for item in items:
            item = {**item, "fetched_at": fetched_at}
            file.write(json.dumps(item, ensure_ascii=False))
            file.write("\n")
    LOGGER.info("Saved %d items to <%s>", len(items), output_path)

    return output_path


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Pull all posts and video pages from a WordPress site's feeds",
    )
    parser.add_argument(
        "--site",
        default=DEFAULT_SITE,
        help="Base URL of the WordPress site",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_DIR / "data" / "wordpress",
        help="Directory to save the raw data to",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds to wait between requests",
    )
    parser.add_argument(
        "--skip-pages",
        action="store_true",
        help="Don't fetch video pages for their YouTube IDs (only use the cache)",
    )
    parser.add_argument(
        "--verbose",
        action="count",
        default=0,
        help="Verbosity level (repeat for more verbosity)",
    )
    return parser.parse_args()


def _main():
    args = _parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose > 0 else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stdout,
    )
    LOGGER.info(args)

    pull_site(
        args.site,
        args.output_dir.resolve(),
        delay=args.delay,
        fetch_pages=not args.skip_pages,
    )
    LOGGER.info("Done.")


if __name__ == "__main__":
    _main()
