import argparse
import logging
import os
import sys
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
from tqdm import tqdm

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = PROJECT_DIR.parent.parent
DEFAULT_RANKINGS_DIR = BASE_DIR.parent / "bgg-ranking-historicals"


def load_counts(path: os.PathLike) -> pl.LazyFrame:
    """Scan num_ratings.parquet or num_collections.parquet.

    One row per game and day with a count: columns bgg_id, day and the count
    (num_ratings or num_collections). Use window_counts() to get the counts around
    a review in the shape the model needs.
    """

    return pl.scan_parquet(Path(path))


def window_counts(
    counts: pl.LazyFrame,
    *,
    start: date,
    end: date,
    values: str,
) -> pl.DataFrame:
    """Counts per game (columns) and day (rows) from start to end, for the model.

    Rows are the days between start and end with any count. A game's value missing
    on one of these days is interpolated linearly by date between its surrounding
    values (including its last value before start and its first value after end),
    and carried forward after its last value. Games without any value up to that
    day stay null. This gives the same values as interpolating the whole history.

    Reshapes with numpy, as polars' pivot takes minutes for 100k games.
    """

    in_window = counts.filter(pl.col("day").is_between(start, end))
    last_before = (
        counts.filter(pl.col("day") < start)
        .group_by("bgg_id")
        .agg(pl.col("day", values).sort_by("day").last())
    )
    first_after = (
        counts.filter(pl.col("day") > end)
        .group_by("bgg_id")
        .agg(pl.col("day", values).sort_by("day").first())
    )
    days = in_window.select("day").unique()
    games = pl.concat(
        [in_window.select("bgg_id"), last_before.select("bgg_id")]
    ).unique()
    grid = (
        games.join(days, how="cross")
        .join(in_window, on=("bgg_id", "day"), how="left")
        .select("bgg_id", "day", values)
    )

    filled = (
        pl.concat(
            [
                last_before.select("bgg_id", "day", values),
                grid,
                first_after.select("bgg_id", "day", values),
            ]
        )
        .sort("bgg_id", "day")
        .with_columns(pl.col(values).interpolate_by("day").over("bgg_id"))
        .with_columns(pl.col(values).fill_null(strategy="forward").over("bgg_id"))
        .filter(pl.col("day").is_between(start, end))
        .with_columns(pl.col(values).cast(pl.Int64))
        .collect()
    )

    # Every game has a row for every day, sorted by game and day
    window_days = filled["day"].unique().sort()
    bgg_ids = filled["bgg_id"].unique(maintain_order=True)
    array = filled[values].to_numpy().reshape(len(bgg_ids), len(window_days)).T
    return pl.concat(
        [
            window_days.cast(pl.Datetime).alias("timestamp").to_frame(),
            pl.from_numpy(array, schema=[str(bgg_id) for bgg_id in bgg_ids])
            .fill_nan(None)
            .cast(pl.Int64),
        ],
        how="horizontal",
    )


# A game's count is irregular if, from one day to the next, it rises by more than
# IRREGULAR_JUMP_FACTOR times its typical new ratings per day plus
# IRREGULAR_MIN_JUMP, or falls by more than IRREGULAR_MAX_DROP
IRREGULAR_JUMP_FACTOR = 10
IRREGULAR_MIN_JUMP = 20
IRREGULAR_MAX_DROP = 20


def irregular_games(window: pl.DataFrame) -> list[int]:
    """Games whose count jumps or drops in the window in a way new ratings don't
    explain, e.g. when BGG merges two entries (a jump that stays) or removes a
    burst of spam ratings (a drop), see the IRREGULAR_* constants.

    window as returned by window_counts(). A game's typical new ratings per day
    are the median over the window. Games without a count on every day are left
    out (they can't be control games anyway).
    """

    counts = window.drop("timestamp")
    complete = [column for column in counts.columns if counts[column].null_count() == 0]
    if len(window) < 2 or not complete:
        return []

    values = counts.select(complete).to_numpy().astype(float)
    num_days = window["timestamp"].diff().dt.total_days().to_numpy()[1:]
    steps = np.diff(values, axis=0)
    rates = steps / num_days.reshape(-1, 1)
    typical = np.median(np.abs(rates), axis=0)
    irregular = (rates > IRREGULAR_JUMP_FACTOR * typical + IRREGULAR_MIN_JUMP).any(
        axis=0
    ) | (steps < -IRREGULAR_MAX_DROP).any(axis=0)
    return [int(column) for column in np.array(complete)[irregular]]


def rankings_files(
    rankings_dir: os.PathLike,
    *,
    subdirs: Iterable[str] = ("partial", "dumps"),
    min_date: date | None = None,
) -> list[Path]:
    """Snapshot files in the rankings directory and its given subdirectories.

    Subdirectories hold snapshots that don't belong at the top level: partial/ for
    incomplete ones (their rows are valid, but some games are missing), dumps/ for
    BGG's official data dumps (in their own format, see scan_rankings_file()).
    """

    rankings_dir = Path(rankings_dir).resolve()
    files = []
    for directory in (rankings_dir, *(rankings_dir / subdir for subdir in subdirs)):
        dir_files = sorted(directory.glob("*.csv"))
        LOGGER.info("Found %d rankings files in <%s>", len(dir_files), directory)
        files.extend(dir_files)

    if min_date:
        LOGGER.info("Filtering rankings files by min date <%s>", min_date)
        files = [
            file for file in files if date.fromisoformat(file.stem[:10]) >= min_date
        ]

    return files


def scan_rankings_file(file: Path) -> pl.LazyFrame:
    """Number of ratings per game from one snapshot file, in either format.

    Snapshots have the columns "ID" and "Users rated". BGG's data dumps have "id"
    and "usersrated", and also list unranked games and expansions; expansions and
    rows without any ratings are skipped.
    """

    rankings = pl.scan_csv(file)
    if "ID" not in rankings.collect_schema().names():
        rankings = rankings.filter(
            pl.col("is_expansion") == 0,
            pl.col("usersrated") > 0,
        ).rename({"id": "ID", "usersrated": "Users rated"})
    return rankings.select(
        pl.col("ID").alias("bgg_id"),
        pl.lit(date.fromisoformat(file.stem[:10])).alias("day"),
        pl.col("Users rated").alias("num_ratings"),
    )


def process_rankings_counts(
    files: Iterable[Path],
    *,
    min_ratings: int = 1,
    progress_bar: bool = False,
) -> pl.DataFrame:
    """Number of ratings per game and day from the snapshot files.

    One row per game and day: takes the highest count per game and day, and only
    keeps games that reach at least min_ratings ratings on some day. Missing
    values are filled in per review, see window_counts().
    """

    files = list(files)
    LOGGER.info("Processing %d rankings files", len(files))

    rankings_dfs: Iterable[pl.LazyFrame] = (scan_rankings_file(file) for file in files)

    if progress_bar:
        rankings_dfs = tqdm(rankings_dfs, total=len(files))

    # Read all files first: with the aggregation in the same query, polars warned
    # "POLARS_MAX_BLOCKING_THREAD_COUNT reached (512), this may indicate a deadlock"
    rankings = pl.concat(rankings_dfs).collect()
    LOGGER.info("Read %d rows", len(rankings))

    rankings_counts = (
        rankings.lazy()
        .group_by("bgg_id", "day")
        .agg(pl.col("num_ratings").max())
        .filter(pl.col("num_ratings").max().over("bgg_id") >= min_ratings)
        .sort("bgg_id", "day")
        .collect()
    )
    LOGGER.info(
        "Processed rankings data has %d rows for %d games with at least %d ratings",
        len(rankings_counts),
        rankings_counts["bgg_id"].n_unique(),
        min_ratings,
    )

    return rankings_counts


def process_collection_counts(
    ratings_file: os.PathLike,
    *,
    min_date: date | None = None,
) -> pl.DataFrame:
    """Number of collection items per game and day from the ratings file.

    One row per game and day with new collection items. Missing values are filled
    in per review, see window_counts().
    """

    ratings_file = Path(ratings_file).resolve()
    LOGGER.info("Processing collection data from <%s>", ratings_file)

    schema = {
        "bgg_id": pl.Int64,
        "updated_at": pl.Datetime,
    }

    collection_counts = (
        pl.scan_ndjson(ratings_file, schema=schema)
        .drop_nulls()
        .sort("bgg_id", "updated_at")
        .group_by_dynamic("updated_at", every="1d", group_by="bgg_id")
        .agg(pl.len().alias("num_collections"))
        .select(
            "bgg_id",
            pl.col("updated_at").dt.date().alias("day"),
            pl.col("num_collections").cum_sum().over("bgg_id").cast(pl.Int64),
        )
    )
    if min_date:
        collection_counts = collection_counts.filter(pl.col("day") >= min_date)
    result = collection_counts.sort("bgg_id", "day").collect()
    LOGGER.info(
        "Processed collection data has %d rows for %d games",
        len(result),
        result["bgg_id"].n_unique(),
    )

    return result


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Process rankings and collection counts",
    )
    parser.add_argument(
        "--rankings-dir",
        type=Path,
        default=DEFAULT_RANKINGS_DIR,
        help="Directory containing the rankings files",
    )
    parser.add_argument(
        "--subdirs",
        nargs="*",
        default=["partial", "dumps"],
        help="Subdirectories of the rankings directory with more snapshots (default: partial dumps)",
    )
    parser.add_argument(
        "--ratings-file",
        type=Path,
        default=BASE_DIR.parent / "board-game-data" / "scraped" / "bgg_RatingItem.jl",
        help="File containing the ratings data",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_DIR / "data",
        help="Directory to save the results to",
    )
    parser.add_argument(
        "--min-ratings",
        type=int,
        default=1,
        help="Only keep games with at least this many ratings on some day (default: 1)",
    )
    parser.add_argument(
        "--min-date",
        type=date.fromisoformat,
        help="Minimum date to process",
    )
    parser.add_argument(
        "--progress-bar",
        action="store_true",
        help="Show a progress bar",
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

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving results to <%s>", output_dir)

    rankings_dir = Path(args.rankings_dir).resolve()
    if rankings_dir.is_dir():
        files = rankings_files(
            rankings_dir,
            subdirs=args.subdirs,
            min_date=args.min_date,
        )
        rankings_counts = process_rankings_counts(
            files,
            min_ratings=args.min_ratings,
            progress_bar=args.progress_bar,
        )
        rankings_file = output_dir / "num_ratings.parquet"
        LOGGER.info("Saving rankings counts to <%s>", rankings_file)
        rankings_counts.write_parquet(rankings_file)

    ratings_file = Path(args.ratings_file).resolve()
    if ratings_file.is_file():
        collection_counts = process_collection_counts(
            ratings_file=ratings_file,
            min_date=args.min_date,
        )
        collection_file = output_dir / "num_collections.parquet"
        LOGGER.info("Saving collection counts to <%s>", collection_file)
        collection_counts.write_parquet(collection_file)

    LOGGER.info("Done.")


if __name__ == "__main__":
    _main()
