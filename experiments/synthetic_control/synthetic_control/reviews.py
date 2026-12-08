import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import polars as pl


@dataclass(frozen=True, kw_only=True)
class GameData:
    bgg_id: int
    name: str
    date_review: date | datetime
    video_id: str | None = None
    video_title: str | None = None
    days_before: int = 60
    days_after: int = 30
    max_control_games: int = 300

    @property
    def key(self) -> str:
        """Unique name for the review's files: a game can have several reviews."""
        return f"{self.bgg_id}_{self.video_id}" if self.video_id else str(self.bgg_id)


def load_reviews(
    videos_file: os.PathLike,
    *,
    names: Mapping[int, str] | None = None,
) -> tuple[GameData, ...]:
    """The reviews selected in the video table (include is true), oldest first.

    The review date is the date of the YouTube upload (UTC). The name is the
    game's name from names (see outputs.game_names), or the video's title for a
    game without one. See videos/README.md for which videos count as reviews.
    """

    names = names or {}

    videos = (
        pl.read_csv(
            Path(videos_file),
            columns=["video_id", "published_at", "title", "bgg_ids", "include"],
            schema_overrides={"bgg_ids": pl.String, "include": pl.String},
        )
        .filter(pl.col("include") == "true")
        .with_columns(pl.col("published_at").str.to_datetime(time_zone="UTC").dt.date())
        .sort("published_at", "video_id")
    )
    return tuple(
        GameData(
            bgg_id=int(row["bgg_ids"]),
            name=names.get(int(row["bgg_ids"]), row["title"]),
            date_review=row["published_at"],
            video_id=row["video_id"],
            video_title=row["title"],
        )
        for row in videos.iter_rows(named=True)
    )


# The reviews of the 2024 article
REVIEWS_2023 = (
    GameData(
        bgg_id=332686,
        name="John Company",
        date_review=date(2023, 11, 28),
    ),
    GameData(
        bgg_id=330592,
        name="Phantom Ink",
        date_review=date(2023, 10, 26),
    ),
    GameData(
        bgg_id=368061,
        name="Zoo Vadis",
        date_review=date(2023, 10, 19),
    ),
    GameData(
        bgg_id=358386,
        name="Moon",
        date_review=date(2023, 10, 12),
    ),
    GameData(
        bgg_id=351538,
        name="Bamboo",
        date_review=date(2023, 10, 5),
    ),
    GameData(
        bgg_id=350184,
        name="Earth",
        date_review=date(2023, 9, 28),
    ),
    GameData(
        bgg_id=354568,
        name="Amun-Re",
        date_review=date(2023, 9, 22),
    ),
    GameData(
        bgg_id=11,
        name="Bohnanza",
        date_review=date(2023, 9, 14),
    ),
    GameData(
        bgg_id=311031,
        name="Five Three Five",
        date_review=date(2023, 8, 23),
    ),
    GameData(
        bgg_id=298383,
        name="Golem",
        date_review=date(2023, 8, 17),
    ),
    GameData(
        bgg_id=386937,
        name="Lacuna",
        date_review=date(2023, 8, 3),
    ),
    GameData(
        bgg_id=331571,
        name="My Gold Mine",
        date_review=date(2023, 7, 19),
    ),
    GameData(
        bgg_id=367771,
        name="Stomp the Plank",
        date_review=date(2023, 7, 6),
    ),
    GameData(
        bgg_id=177478,
        name="IKI",
        date_review=date(2023, 6, 29),
    ),
    GameData(
        bgg_id=362944,
        name="War of the Ring: The Card Game",
        date_review=date(2023, 6, 15),
    ),
    GameData(
        bgg_id=281549,
        name="Beast",
        date_review=date(2023, 6, 9),
    ),
    GameData(
        bgg_id=276086,
        name="Hamlet",
        date_review=date(2023, 5, 25),
    ),
    GameData(
        bgg_id=267609,
        name="Guards of Atlantis II",
        date_review=date(2023, 5, 18),
    ),
    GameData(
        bgg_id=295770,
        name="Frosthaven",
        date_review=date(2023, 5, 11),
    ),
    GameData(
        bgg_id=350205,
        name="Horseless Carriage",
        date_review=date(2023, 2, 9),
    ),
    GameData(
        bgg_id=811,
        name="Rummikub",
        date_review=date(2023, 1, 26),
    ),
    GameData(
        bgg_id=366013,
        name="Heat: Pedal to the Metal",
        date_review=date(2022, 12, 22),
    ),
)


@dataclass(frozen=True, kw_only=True)
class GameResult:
    game_data: GameData
    num_ratings_before_review: int
    new_ratings: int
    new_ratings_predicted: int
    susd_effect: int
    # Effect relative to the predicted new ratings after the review, None if the
    # synthetic game predicted none (the 2024 article's results: relative to the
    # actual new ratings)
    susd_effect_rel: float | None
    # RMSE of the daily rates before the review relative to the game's mean rate
    # and in ratings per day
    fit_error: float
    fit_error_ratings: float
    poor_fit: bool
    # 1 / sum(weights**2): k for equal weights on k control games
    effective_controls: float
    # Days with a count before the review (at most the window's days before it)
    history_days: int
    short_history: bool
    # Count at the review relative to the first count in the window: how
    # recently the game took off (a measure only, not a flag)
    growth_ratio: float
    # RMSE of the gap between the game's and the synthetic count before the
    # review, relative to the game's increase over that time
    count_gap: float
    # The same in ratings
    count_gap_ratings: float
    poor_count_fit: bool
    few_controls: bool
    model: dict[int, float]
    model_str: str
    plot_path_ratings: os.PathLike | None
    plot_path_synthetic_control: os.PathLike | None
    # Placebo test, only for the games it was run for
    placebo_games: int | None = None
    placebo_larger_effect: int | None = None
    # Another review of the same game falls into the window, set by __main__
    other_review_in_window: bool = False
    plot_path_effect: os.PathLike | None = None
    plot_path_placebo: os.PathLike | None = None
