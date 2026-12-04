"""Pull all uploads of a YouTube channel via the YouTube Data API v3.

Writes the raw API responses to ``data/youtube/<channel>/``:

* ``channel.json``: the channel resource, the fetch timestamp and the members of
  the (undocumented) Shorts and live stream playlists
* ``videos.jl``: one video resource per line
* ``playlists.jl``: one public playlist per line, with the IDs of its videos

The API key is read from the ``YOUTUBE_API_KEY`` environment variable or from a
``.env`` file (``--env-file``, else the first one found in the current directory,
this project or any of their parents).
"""

import argparse
import json
import logging
import os
import sys
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode

from synthetic_control import web

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent

API_URL = "https://www.googleapis.com/youtube/v3"
API_KEY_VAR = "YOUTUBE_API_KEY"
DEFAULT_CHANNEL = "@shutupandsitdown"
MAX_RESULTS = 50
VIDEO_PARTS = (
    "snippet",
    "contentDetails",
    "statistics",
    "status",
    "liveStreamingDetails",
    "paidProductPlacementDetails",
    "topicDetails",
)
# Undocumented, but widely used: replacing the "UC" prefix of a channel ID with
# these prefixes yields playlists of only that channel's Shorts or live streams.
HIDDEN_PLAYLIST_PREFIXES = {
    "shorts": "UUSH",
    "livestreams": "UULV",
}


class YouTubeApiError(RuntimeError):
    def __init__(self, code: int, reason: str | None, message: str | None):
        super().__init__(f"YouTube API error {code} ({reason}): {message}")
        self.code = code
        self.reason = reason


def read_env_file(path: Path) -> dict[str, str]:
    """Parse simple KEY=VALUE lines of a .env file."""

    result = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        result[key.strip()] = value.strip().strip("'\"")
    return result


def _env_file_candidates() -> Iterator[Path]:
    seen = set()
    for start in (Path.cwd(), PROJECT_DIR):
        for directory in (start, *start.parents):
            path = directory / ".env"
            if path not in seen:
                seen.add(path)
                yield path


def load_api_key(env_file: Path | None = None) -> str:
    if api_key := os.environ.get(API_KEY_VAR):
        LOGGER.info("Using %s from the environment", API_KEY_VAR)
        return api_key

    candidates = [env_file] if env_file else _env_file_candidates()
    for path in candidates:
        if path.is_file() and (api_key := read_env_file(path).get(API_KEY_VAR)):
            LOGGER.info("Using %s from <%s>", API_KEY_VAR, path)
            return api_key

    raise SystemExit(f"Set {API_KEY_VAR} in the environment or in a .env file")


def _api_error(exc: HTTPError) -> YouTubeApiError:
    try:
        error = json.load(exc)["error"]
        reason = (error.get("errors") or [{}])[0].get("reason")
        message = error.get("message")
    except (ValueError, KeyError):
        reason, message = None, exc.reason
    return YouTubeApiError(exc.code, reason, message)


def api_get(endpoint: str, params: dict[str, Any], api_key: str) -> dict[str, Any]:
    try:
        body = web.get(
            f"{API_URL}/{endpoint}?{urlencode(params)}",
            # Send the key as a header so it never ends up in URLs or logs
            {"X-Goog-Api-Key": api_key, "Accept": "application/json"},
        )
    except HTTPError as exc:
        raise _api_error(exc) from None
    return json.loads(body)


def paginate(
    endpoint: str,
    params: dict[str, Any],
    api_key: str,
) -> Iterator[dict[str, Any]]:
    params = {**params, "maxResults": MAX_RESULTS}
    while True:
        data = api_get(endpoint, params, api_key)
        yield from data.get("items", ())
        if not (page_token := data.get("nextPageToken")):
            return
        params["pageToken"] = page_token


def fetch_channel(channel: str, api_key: str) -> dict[str, Any]:
    """Fetch a channel by its ID ("UC...") or its handle ("@...")."""

    params = {"part": "snippet,contentDetails,statistics"}
    params["forHandle" if channel.startswith("@") else "id"] = channel
    items = api_get("channels", params, api_key).get("items")
    if not items:
        raise ValueError(f"Channel <{channel}> not found")
    return items[0]


def fetch_playlist_video_ids(playlist_id: str, api_key: str) -> list[str]:
    items = paginate(
        "playlistItems",
        {"part": "contentDetails", "playlistId": playlist_id},
        api_key,
    )
    return [item["contentDetails"]["videoId"] for item in items]


def fetch_hidden_playlist(
    channel_id: str,
    prefix: str,
    api_key: str,
) -> list[str] | None:
    """Video IDs of a hidden playlist, or None if YouTube doesn't provide it."""

    playlist_id = prefix + channel_id.removeprefix("UC")
    try:
        return fetch_playlist_video_ids(playlist_id, api_key)
    except YouTubeApiError as exc:
        if exc.code != 404:
            raise
        LOGGER.warning("Hidden playlist <%s> not found", playlist_id)
        return None


def fetch_videos(video_ids: Iterable[str], api_key: str) -> list[dict[str, Any]]:
    video_ids = list(video_ids)
    videos = []
    for start in range(0, len(video_ids), MAX_RESULTS):
        batch = video_ids[start : start + MAX_RESULTS]
        data = api_get(
            "videos",
            {"part": ",".join(VIDEO_PARTS), "id": ",".join(batch)},
            api_key,
        )
        videos.extend(data.get("items", ()))
    return videos


def fetch_playlists(channel_id: str, api_key: str) -> list[dict[str, Any]]:
    playlists = paginate(
        "playlists",
        {"part": "snippet,contentDetails", "channelId": channel_id},
        api_key,
    )
    return [
        {
            "playlist": playlist,
            "video_ids": fetch_playlist_video_ids(playlist["id"], api_key),
        }
        for playlist in playlists
    ]


def channel_slug(channel: dict[str, Any]) -> str:
    custom_url = channel["snippet"].get("customUrl") or channel["id"]
    return custom_url.removeprefix("@").lower()


def _write_jsonl(path: Path, items: Iterable[dict[str, Any]]) -> int:
    count = 0
    with path.open("w") as file:
        for item in items:
            file.write(json.dumps(item, ensure_ascii=False))
            file.write("\n")
            count += 1
    return count


def pull_channel(channel: str, api_key: str, output_dir: Path) -> Path:
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    channel_data = fetch_channel(channel, api_key)
    channel_id = channel_data["id"]
    LOGGER.info(
        "Found channel <%s> (%s) with %s videos",
        channel_data["snippet"]["title"],
        channel_id,
        channel_data["statistics"].get("videoCount"),
    )

    uploads_id = channel_data["contentDetails"]["relatedPlaylists"]["uploads"]
    video_ids = fetch_playlist_video_ids(uploads_id, api_key)
    LOGGER.info("Found %d uploads in playlist <%s>", len(video_ids), uploads_id)

    videos = fetch_videos(video_ids, api_key)
    LOGGER.info("Fetched details for %d videos", len(videos))
    if missing := set(video_ids) - {video["id"] for video in videos}:
        LOGGER.warning("No details for %d videos: %s", len(missing), sorted(missing))

    hidden_playlists = {
        name: fetch_hidden_playlist(channel_id, prefix, api_key)
        for name, prefix in HIDDEN_PLAYLIST_PREFIXES.items()
    }
    for name, ids in hidden_playlists.items():
        LOGGER.info("Hidden playlist <%s>: %s videos", name, ids and len(ids))

    playlists = fetch_playlists(channel_id, api_key)
    LOGGER.info("Fetched %d public playlists", len(playlists))

    channel_dir = output_dir / channel_slug(channel_data)
    channel_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving raw data to <%s>", channel_dir)

    with (channel_dir / "channel.json").open("w") as file:
        json.dump(
            {
                "fetched_at": fetched_at,
                "channel": channel_data,
                "hidden_playlists": hidden_playlists,
            },
            file,
            ensure_ascii=False,
            indent=2,
        )
    _write_jsonl(channel_dir / "videos.jl", videos)
    _write_jsonl(channel_dir / "playlists.jl", playlists)

    return channel_dir


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Pull all uploads of a YouTube channel via the YouTube Data API",
    )
    parser.add_argument(
        "--channel",
        default=DEFAULT_CHANNEL,
        help="Channel handle (@...) or ID (UC...)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_DIR / "data" / "youtube",
        help="Directory to save the raw API responses to",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        help=f".env file to read {API_KEY_VAR} from",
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

    api_key = load_api_key(args.env_file)
    pull_channel(args.channel, api_key, args.output_dir.resolve())
    LOGGER.info("Done.")


if __name__ == "__main__":
    _main()
