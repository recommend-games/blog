"""Build the video tables for the SU&SD effect analysis from the raw pulls.

Combines the raw YouTube data (see ``youtube.py``) and the raw WordPress data
(see ``wordpress.py``) into two CSV files:

* ``videos/<channel>.csv``: one row per YouTube upload with the API data, the
  video's page on the website (if any), columns to fill in by hand, and whether
  the video counts as a review in the analysis (see ``exclude_reason``).
  Hand-filled columns survive rebuilds, as do rows of videos that have since
  disappeared from the channel.
* ``videos/<channel>_website.csv``: one row per post or video page on the website.

Cells with several values separate them with "; ".
"""

import argparse
import csv
import json
import logging
import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent

SEPARATOR = "; "
MAX_TEXT_LENGTH = 500
MANUAL_COLUMNS = ("bgg_ids", "notes")
VIDEO_COLUMNS = (
    "video_id",
    "published_at",
    "title",
    "bgg_ids",
    "include",
    "exclude_reason",
    "notes",
    "duration_s",
    "is_short",
    "is_livestream",
    "has_paid_promotion",
    "view_count",
    "like_count",
    "comment_count",
    "playlists",
    "tags",
    "description",
    "chapters",
    "website_url",
    "website_published_at",
    "website_author",
    "website_categories",
    "website_tags",
    "website_excerpt",
    "url",
    "fetched_at",
)
WEBSITE_COLUMNS = (
    "post_type",
    "post_id",
    "published_at",
    "title",
    "url",
    "author",
    "categories",
    "tags",
    "youtube_ids",
    "comment_count",
    "excerpt",
    "fetched_at",
)

DURATION_RE = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")
WHITESPACE_RE = re.compile(r"\s+")
URL_RE = re.compile(r"https?://\S+")
CHAPTER_RE = re.compile(
    r"^[ \t]*((?:\d{1,2}:)?\d{1,2}:\d{2})[ \t]*[-–—:|]?[ \t]*(\S.*?)[ \t]*$",
    re.MULTILINE,
)
MIN_SUMMARY_CHARS = 40

# Which videos count as reviews in the analysis
REVIEW_CATEGORIES = {"Reviews", "The Opener", "Card Games that Don't Suck"}
NON_REVIEW_CATEGORIES = {"Let's Play", "Learn to Play", "Top 100", "News", "Misc"}
NON_REVIEW_PLAYLISTS = {"Let's Play", "How to Play"}
REVIEW_PLAYLIST = "Board Game Reviews"
REVIEW_TITLE_RE = re.compile(r"\breview\b", re.IGNORECASE)
# A video uploaded more than this many days after its website page is a re-upload
MAX_REUPLOAD_DELAY_DAYS = 7
# Re-uploads the date rule can't catch because they have no website page
KNOWN_REUPLOADS = {
    "EK5BoHSmi5A",  # Skull (2018), old-style title "<Game> - Shut Up & Sit Down Review"
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open() as file:
        return [json.loads(line) for line in file if line.strip()]


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _int(value: Any) -> int | None:
    return None if value is None or value == "" else int(value)


def truncate(text: str | None, max_length: int = MAX_TEXT_LENGTH) -> str:
    text = WHITESPACE_RE.sub(" ", text or "").strip()
    return text if len(text) <= max_length else text[: max_length - 1].rstrip() + "…"


def summary(description: str | None) -> str:
    """The description's first paragraph of prose, skipping links and chapters."""

    for paragraph in re.split(r"\n\s*\n", description or ""):
        if CHAPTER_RE.match(paragraph):
            continue
        prose = re.sub(r"\W", "", URL_RE.sub("", paragraph))
        if len(prose) >= MIN_SUMMARY_CHARS:
            return truncate(paragraph)
    return ""


def chapters(description: str | None) -> list[str]:
    """Chapter titles from timestamp lines like "01:19 - Loners"."""

    return [title for _, title in CHAPTER_RE.findall(description or "")]


def parse_duration(duration: str | None) -> int | None:
    """Seconds of an ISO 8601 duration like PT1H2M3S."""

    if not duration or not (match := DURATION_RE.fullmatch(duration)):
        return None
    days, hours, minutes, seconds = (int(group or 0) for group in match.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _youtube_ids(item: dict[str, Any]) -> list[str]:
    return _unique(
        [*(item.get("page_youtube_ids") or ()), *item["content_youtube_ids"]]
    )


def match_website_items(items: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map YouTube IDs to the website item that is clearly about that video.

    That's a video page whose main embed is the video, else a post that embeds
    that video and nothing else. Round-ups that embed many videos (gift guides,
    convention coverage, ...) are skipped, as their tags would be misleading.
    """

    video_pages = defaultdict(list)
    single_posts = defaultdict(list)
    for item in items:
        if item["post_type"] == "videos" and item.get("page_youtube_ids"):
            video_pages[item["page_youtube_ids"][0]].append(item)
        elif len(ids := _youtube_ids(item)) == 1:
            single_posts[ids[0]].append(item)

    matches = {}
    for video_id in video_pages.keys() | single_posts.keys():
        candidates = video_pages.get(video_id) or single_posts[video_id]
        matches[video_id] = min(candidates, key=lambda item: item["published_at"])
    return matches


def video_rows(
    channel_data: dict[str, Any],
    videos: Iterable[dict[str, Any]],
    playlists: Iterable[dict[str, Any]],
    website_items: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    hidden_playlists = channel_data.get("hidden_playlists") or {}
    shorts = hidden_playlists.get("shorts")
    shorts = None if shorts is None else set(shorts)
    livestreams = hidden_playlists.get("livestreams")
    livestreams = None if livestreams is None else set(livestreams)

    playlist_titles = defaultdict(set)
    for playlist in playlists:
        for video_id in playlist["video_ids"]:
            playlist_titles[video_id].add(playlist["playlist"]["snippet"]["title"])

    website = match_website_items(website_items)
    LOGGER.info("Matched %d videos to pages on the website", len(website))

    rows = []
    for video in videos:
        video_id = video["id"]
        snippet = video["snippet"]
        statistics = video.get("statistics") or {}
        placement = video.get("paidProductPlacementDetails") or {}
        page = website.get(video_id) or {}
        rows.append(
            {
                "video_id": video_id,
                "published_at": snippet["publishedAt"],
                "title": snippet["title"],
                **dict.fromkeys(MANUAL_COLUMNS),
                "duration_s": parse_duration(
                    (video.get("contentDetails") or {}).get("duration")
                ),
                "is_short": None if shorts is None else video_id in shorts,
                "is_livestream": (
                    None if livestreams is None else video_id in livestreams
                ),
                "has_paid_promotion": placement.get("hasPaidProductPlacement"),
                "view_count": _int(statistics.get("viewCount")),
                "like_count": _int(statistics.get("likeCount")),
                "comment_count": _int(statistics.get("commentCount")),
                "playlists": sorted(playlist_titles[video_id]),
                "tags": snippet.get("tags") or [],
                "description": summary(snippet.get("description")),
                "chapters": chapters(snippet.get("description")),
                "website_url": page.get("url"),
                "website_published_at": page.get("published_at"),
                "website_author": page.get("author"),
                "website_categories": page.get("categories") or [],
                "website_tags": page.get("tags") or [],
                "website_excerpt": truncate(page.get("excerpt")),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "fetched_at": channel_data["fetched_at"],
            }
        )
    return rows


def _as_list(value: Any) -> list[str]:
    """Values of a list cell, fresh from the API (list) or read from the CSV (str)."""

    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return [v.strip() for v in (value or "").split(SEPARATOR.strip()) if v.strip()]


def _as_bool(value: Any) -> bool:
    return value is True or value == "true"


def _days_between(earlier: str, later: str) -> int:
    return (date.fromisoformat(later[:10]) - date.fromisoformat(earlier[:10])).days


def expansion_ids(dumps_dir: Path) -> set[int]:
    """BGG IDs of all expansions, from the latest BGG data dump in dumps_dir."""

    dump_file = max(dumps_dir.glob("*.csv"))
    with dump_file.open(newline="") as file:
        ids = {
            int(row["id"]) for row in csv.DictReader(file) if row["is_expansion"] == "1"
        }
    LOGGER.info("Loaded %d expansion IDs from <%s>", len(ids), dump_file)
    return ids


def exclude_reason(row: dict[str, Any], expansions: set[int]) -> str | None:
    """Why a video doesn't count as a review in the analysis, None if it does.

    Rules, in order: no Shorts, livestreams or paid content; exactly one game,
    which isn't an expansion; no re-uploads (uploaded more than a week after the
    website page, or known); then a review by the website's category, else by
    playlist or title.
    """

    if _as_bool(row.get("is_short")):
        return "short"
    if _as_bool(row.get("is_livestream")):
        return "livestream"
    if _as_bool(row.get("has_paid_promotion")):
        return "paid"
    bgg_ids = _as_list(row.get("bgg_ids"))
    if len(bgg_ids) != 1:
        return "not-one-game"
    if int(bgg_ids[0]) in expansions:
        return "expansion"
    if row["video_id"] in KNOWN_REUPLOADS or (
        row.get("website_published_at")
        and _days_between(row["website_published_at"], row["published_at"])
        > MAX_REUPLOAD_DELAY_DAYS
    ):
        return "re-upload"

    categories = set(_as_list(row.get("website_categories")))
    playlists = set(_as_list(row.get("playlists")))
    if categories & NON_REVIEW_CATEGORIES or playlists & NON_REVIEW_PLAYLISTS:
        return "not-a-review"
    if categories & REVIEW_CATEGORIES:
        return None
    if not categories and (
        REVIEW_PLAYLIST in playlists or REVIEW_TITLE_RE.search(row.get("title") or "")
    ):
        return None
    return "not-a-review"


def add_selection(
    rows: list[dict[str, Any]],
    expansions: set[int],
) -> list[dict[str, Any]]:
    for row in rows:
        row["exclude_reason"] = exclude_reason(row, expansions)
        row["include"] = row["exclude_reason"] is None
    return rows


def website_rows(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "post_type": item["post_type"],
            "post_id": item["post_id"],
            "published_at": item["published_at"],
            "title": item["title"],
            "url": item["url"],
            "author": item["author"],
            "categories": item["categories"],
            "tags": item["tags"],
            "youtube_ids": _youtube_ids(item),
            "comment_count": item["comment_count"],
            "excerpt": truncate(item["excerpt"]),
            "fetched_at": item.get("fetched_at"),
        }
        for item in items
    ]


def keep_manual_columns(
    rows: list[dict[str, Any]],
    existing_path: Path,
) -> list[dict[str, Any]]:
    """Carry over hand-filled columns, and rows of videos no longer on the channel."""

    if not existing_path.is_file():
        return rows

    with existing_path.open(newline="") as file:
        existing = {row["video_id"]: row for row in csv.DictReader(file)}

    for row in rows:
        if old_row := existing.pop(row["video_id"], None):
            for column in MANUAL_COLUMNS:
                row[column] = old_row.get(column) or None

    if existing:
        LOGGER.warning(
            "Keeping %d rows of videos that are no longer on the channel: %s",
            len(existing),
            sorted(existing),
        )
    return rows + list(existing.values())


def _format(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return SEPARATOR.join(str(v) for v in value)
    return str(value)


def write_csv(
    path: Path,
    rows: Iterable[dict[str, Any]],
    columns: Iterable[str],
    sort_by: tuple[str, ...],
) -> None:
    columns = tuple(columns)
    rows = sorted(
        rows,
        key=lambda row: tuple(_format(row.get(key)) for key in sort_by),
        reverse=True,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: _format(row.get(column)) for column in columns})
    LOGGER.info("Saved %d rows to <%s>", len(rows), path)


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Build the video tables from the raw YouTube and WordPress data",
    )
    parser.add_argument(
        "--youtube-dir",
        type=Path,
        default=PROJECT_DIR / "data" / "youtube" / "shutupandsitdown",
        help="Directory with the raw YouTube data",
    )
    parser.add_argument(
        "--wordpress-file",
        type=Path,
        default=PROJECT_DIR
        / "data"
        / "wordpress"
        / "shutupandsitdown-com"
        / "posts.jl",
        help="File with the raw WordPress data (optional)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_DIR / "videos" / "shutupandsitdown.csv",
        help="Video table to create or update",
    )
    parser.add_argument(
        "--website-output",
        type=Path,
        default=PROJECT_DIR / "videos" / "shutupandsitdown_website.csv",
        help="Website table to create or overwrite",
    )
    parser.add_argument(
        "--dumps-dir",
        type=Path,
        default=PROJECT_DIR.parent.parent.parent / "bgg-ranking-historicals" / "dumps",
        help="Directory with BGG's data dumps; the latest one tells which games are expansions",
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

    youtube_dir = args.youtube_dir.resolve()
    channel_data = json.loads((youtube_dir / "channel.json").read_text())
    videos = _read_jsonl(youtube_dir / "videos.jl")
    playlists = _read_jsonl(youtube_dir / "playlists.jl")
    LOGGER.info("Loaded %d videos from <%s>", len(videos), youtube_dir)

    wordpress_file = args.wordpress_file.resolve()
    if wordpress_file.is_file():
        website_items = _read_jsonl(wordpress_file)
        LOGGER.info("Loaded %d website items", len(website_items))
    else:
        LOGGER.warning("No website data at <%s>", wordpress_file)
        website_items = []

    expansions = expansion_ids(args.dumps_dir.resolve())

    output = args.output.resolve()
    rows = video_rows(channel_data, videos, playlists, website_items)
    rows = add_selection(keep_manual_columns(rows, output), expansions)
    LOGGER.info(
        "%d of %d videos count as reviews",
        sum(row["include"] for row in rows),
        len(rows),
    )
    write_csv(output, rows, VIDEO_COLUMNS, sort_by=("published_at", "video_id"))

    if website_items:
        write_csv(
            args.website_output.resolve(),
            website_rows(website_items),
            WEBSITE_COLUMNS,
            sort_by=("published_at", "post_id"),
        )

    LOGGER.info("Done.")


if __name__ == "__main__":
    _main()
