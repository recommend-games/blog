# SU&SD video tables

Data for the follow-up to the SU&SD effect article ([#220](https://gitlab.com/recommend.games/blog/-/work_items/220)).

* `shutupandsitdown.csv`: every upload on the [SU&SD YouTube channel](https://www.youtube.com/@shutupandsitdown), one row per video. The columns `bgg_ids` and `notes` are filled in by hand. `include` and `exclude_reason` are computed from the other columns. Every other column comes from the YouTube Data API and the SU&SD website. All but the hand-filled columns are overwritten on each rebuild.
* `shutupandsitdown_website.csv`: every post and video page on [shutupandsitdown.com](https://www.shutupandsitdown.com/).

Cells with several values separate them with `; `.

## Refreshing the data

From `experiments/synthetic_control`:

```bash
python -m synthetic_control.youtube    # needs YOUTUBE_API_KEY in the environment or a .env file
python -m synthetic_control.wordpress  # fetches each new video page once, 1 request per second
python -m synthetic_control.videos     # rebuilds both tables, keeps the hand-filled columns
```

`videos.py` also reads the latest of BGG's data dumps to tell which games are expansions, from `bgg-ranking-historicals/dumps/` next to this repository; pass `--dumps-dir` for another location (e.g. when working in a git worktree).

The raw responses go to `data/`, which isn't tracked. The website blocks its REST API (`/wp-json/` returns 403), so `wordpress.py` reads the public RSS feeds instead.

## Columns to fill in by hand

| Column | Meaning |
| :----- | :------ |
| `bgg_ids` | BGG ID(s) of the game(s) the video is about |
| `notes` | Anything else, e.g. an SU&SD Presents game |

Rows of videos that disappear from the channel are kept, so nothing filled in gets lost.

## Which videos count as reviews

`include` is `true` if the video counts as a review (a treatment) in the analysis. Otherwise `exclude_reason` says why not, giving the first of these rules the video fails:

| `exclude_reason` | Rule |
| :--------------- | :--- |
| `short` | YouTube Shorts |
| `livestream` | Livestreams |
| `paid` | Videos with the "includes paid promotion" declaration |
| `not-one-game` | `bgg_ids` doesn't name exactly one game |
| `expansion` | The game is an expansion on BGG (expansions aren't in the ranking data) |
| `re-upload` | Uploaded more than 7 days after the video's page on the website, or a known re-upload without a website page (Skull) |
| `not-a-review` | The website category is "Let's Play", "Learn to Play", "Top 100", "News" or "Misc", or the video is in the "Let's Play" or "How to Play" playlist; otherwise, a video counts as a review if its website category is "Reviews", "The Opener" or "Card Games that Don't Suck", or, without any website category, if it's in the "Board Game Reviews" playlist or has "review" in its title |

The rules live in `exclude_reason()` in `synthetic_control/videos.py`. Whether a reviewed game has enough ranking data around the video is checked later, in the analysis.

## Other columns

| Column | Source | Caveats |
| :----- | :----- | :------ |
| `published_at` | YouTube API | UTC |
| `duration_s` | YouTube API | |
| `is_short`, `is_livestream` | The channel's hidden Shorts (`UUSH…`) and live (`UULV…`) playlists | Undocumented: blank if YouTube stops providing them |
| `has_paid_promotion` | YouTube API | The creator's "includes paid promotion" declaration |
| `view_count`, `like_count`, `comment_count` | YouTube API | Lifetime totals as of `fetched_at`, not at a fixed time after publication |
| `playlists` | The channel's public playlists | Includes "Board Game Reviews" and "SU&SD Recommends" |
| `tags` | YouTube API | Many videos carry the whole team's names as boilerplate, so this isn't a reliable list of presenters |
| `description` | YouTube API | First paragraph of prose in the description |
| `chapters` | YouTube API | Timestamped chapter titles: the games covered in list videos |
| `website_*` | The video's page on shutupandsitdown.com, e.g. `website_published_at` | Only set if that page embeds the video as its main video, or if a post embeds this video and no other |
