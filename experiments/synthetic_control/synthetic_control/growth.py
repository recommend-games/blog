"""How much BGG itself has grown, as a yardstick for the SU&SD effect per view.

    uv run python -m synthetic_control.growth

Counts the new ratings on BGG per calendar year and per era (see
outputs.ERAS) from data/num_ratings.parquet. Only the ratings beyond each
game's 30th count: from September 2024 on, the data dumps add the games with
fewer than 30 ratings, which the ranking snapshots before them didn't have, so
this keeps the coverage the same over the years. Per era, it also gives the
median extra ratings per 1,000 views of the reviews in the summaries, as they
are and adjusted for BGG's growth since the first era. Writes
results-2026/bgg_growth.md.
"""

import argparse
import logging
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from synthetic_control import init_logging
from synthetic_control.data import load_counts
from synthetic_control.outputs import (
    ERAS,
    _per_thousand_views,
    load_results,
    load_views,
)

LOGGER = logging.getLogger(__name__)

# Ratings a game needs to be ranked, and to be in the ranking snapshots
MIN_RATINGS = 30


def ratings_beyond_minimum(counts: pl.LazyFrame, day: date) -> int:
    """Sum over all games of their ratings beyond the MIN_RATINGS-th, with each
    game's latest count on or before day."""

    return int(
        counts.filter(pl.col("day") <= day)
        .group_by("bgg_id")
        .agg(pl.col("num_ratings").sort_by("day").last())
        .select((pl.col("num_ratings") - MIN_RATINGS).clip(lower_bound=0).sum())
        .collect()
        .item()
    )


def new_ratings_per_year(counts: pl.LazyFrame, start: date, end: date) -> float:
    """New ratings beyond each game's MIN_RATINGS-th from start to end, per
    365 days."""

    new = ratings_beyond_minimum(counts, end) - ratings_beyond_minimum(counts, start)
    return new / (end - start).days * 365


def growth_markdown(
    counts: pl.LazyFrame,
    results: pl.DataFrame,
) -> str:
    """The yearly table and the era table."""

    first_day, last_day = (
        counts.select(pl.col("day").min(), pl.col("day").max().alias("last"))
        .collect()
        .row(0)
    )
    assert isinstance(first_day, date) and isinstance(last_day, date)

    year_rows = []
    for year in range(first_day.year + 1, last_day.year + 1):
        start = date(year, 1, 1)
        end = min(date(year + 1, 1, 1), last_day)
        rate = new_ratings_per_year(counts, start, end)
        partial = "" if end == date(year + 1, 1, 1) else f" (to {end.isoformat()})"
        year_rows.append(f"| {year}{partial} | {rate:,.0f} |")

    # Each era runs from the end of the one before (the first from the first
    # review) to its own end (the last one to the end of the data)
    first_review = results["review_date"].min()
    assert isinstance(first_review, date)
    summary = _per_thousand_views(results.filter("in_summary"))
    era_rows = []
    first_rate: float | None = None
    start = first_review
    for era in ERAS:
        end = min(era.end or last_day, last_day)
        if end - start < timedelta(days=30):
            start = end
            continue
        rate = new_ratings_per_year(counts, start, end)
        first_rate = first_rate or rate
        per_views = (
            summary.filter(pl.col("era") == era.name)["extra_ratings_per_1000_views"]
            .drop_nulls()
            .to_numpy()
        )
        median = float(np.median(per_views)) if len(per_views) else None
        era_rows.append(
            "| "
            + " | ".join(
                [
                    era.name + (" *(preliminary)*" if era.preliminary else ""),
                    f"{start.isoformat()} to {end.isoformat()}",
                    f"{rate:,.0f}",
                    f"{rate / first_rate:.2f}",
                    "–" if median is None else f"{median:+.2f}",
                    "–" if median is None else f"{median / (rate / first_rate):+.2f}",
                ]
            )
            + " |"
        )
        start = end

    return "\n".join(
        [
            "## New ratings on BGG per year",
            "",
            "| Year | New ratings |",
            "| :--- | ---: |",
            *year_rows,
            "",
            "## Per era",
            "",
            (
                "| Era | Period | New ratings a year | Relative to the first era "
                "| Median extra ratings per 1,000 views | Adjusted for BGG's growth |"
            ),
            "| :--- | :---: | ---: | ---: | ---: | ---: |",
            *era_rows,
            "",
            (
                f"New ratings: the ratings beyond each game's {MIN_RATINGS}th, across "
                "all games on BGG, per 365 days. Extra ratings per 1,000 views: median "
                "over the reviews in the summaries, as in angles.md; adjusted: divided "
                "by BGG's growth relative to the first era."
            ),
        ]
    )


def _main():
    parser = argparse.ArgumentParser(
        description="BGG's own growth in new ratings, per year and per era"
    )
    parser.add_argument(
        "--counts-file",
        type=Path,
        default=Path("data/num_ratings.parquet"),
        help="Rating counts, see synthetic_control.data",
    )
    parser.add_argument(
        "--results-path",
        type=Path,
        default=Path("results-2026/results.json"),
    )
    parser.add_argument(
        "--videos-file",
        type=Path,
        default=Path("videos/shutupandsitdown.csv"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Markdown file to write (default: bgg_growth.md next to the results)",
    )
    args = parser.parse_args()
    init_logging(logging.INFO)

    counts = load_counts(args.counts_file)
    results = load_results(args.results_path).join(
        load_views(args.videos_file), on="video_id", how="left"
    )
    table = growth_markdown(counts, results)
    output: os.PathLike = args.output or args.results_path.parent / "bgg_growth.md"
    Path(output).write_text(table + "\n")
    LOGGER.info("Saved BGG's growth to <%s>", output)
    print(table)


if __name__ == "__main__":
    _main()
