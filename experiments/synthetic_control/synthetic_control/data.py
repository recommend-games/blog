import argparse
import logging
import os
import sys
from collections.abc import Iterable
from datetime import date
from itertools import batched
from pathlib import Path

import polars as pl
from tqdm import tqdm

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = PROJECT_DIR.parent.parent
INTERPOLATION_BATCH_SIZE = 1000


def load_counts(path: os.PathLike) -> pl.DataFrame:
    """Read num_ratings.csv or num_collections.csv into memory, ready for the model.

    Returns a timestamp column and one integer column per game.
    """

    return pl.read_csv(Path(path)).select(
        pl.col("day").str.to_datetime().alias("timestamp"),
        pl.exclude("day").cast(pl.Int64),
    )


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
        pl.col("Users rated").alias("num_ratings"),
        pl.lit(file.stem[:10]).alias("day"),
    )


def process_rankings_counts(
    files: Iterable[Path],
    *,
    max_games: int | None = None,
    min_ratings: int = 1,
    progress_bar: bool = False,
) -> pl.DataFrame:
    """Number of ratings per game (columns) and day (rows) from the snapshot files.

    Only games that reach at least min_ratings ratings on some day are kept. Takes
    the highest count per game and day. Values missing between two days (e.g. a
    game missing from a partial snapshot) are interpolated linearly by date, and
    missing values at the end carried forward.
    """

    files = list(files)
    LOGGER.info("Processing %d rankings files", len(files))

    rankings_dfs: Iterable[pl.LazyFrame] = (scan_rankings_file(file) for file in files)

    if progress_bar:
        rankings_dfs = tqdm(rankings_dfs, total=len(files))

    rankings = (
        pl.concat(rankings_dfs)
        .collect()
        .filter(pl.col("num_ratings").max().over("bgg_id") >= min_ratings)
    )
    LOGGER.info(
        "Keeping %d games with at least %d ratings",
        rankings["bgg_id"].n_unique(),
        min_ratings,
    )

    pivoted = rankings.pivot(
        values="num_ratings",
        index="day",
        on="bgg_id",
        aggregate_function="max",
    )
    LOGGER.info("Pivoted rankings data has shape %dx%d", *pivoted.shape)

    top_games = (
        pivoted.select(pl.exclude("day").max())
        .transpose(
            include_header=True,
            header_name="bgg_id",
            column_names=("max_count",),
        )
        .cast(pl.Int32)
        .sort("max_count", descending=True)["bgg_id"]
    )
    if max_games:
        top_games = top_games[:max_games]
    top_games = top_games.sort().cast(pl.String)
    LOGGER.info("Using the %d top games", len(top_games))

    pivoted = pivoted.with_columns(pl.col("day").str.to_date()).sort("day")
    # In batches of columns: all columns at once exceed polars' memory budget
    rankings_counts = pl.concat(
        [
            pivoted.select("day"),
            *(
                pivoted.select(
                    pl.col(*batch)
                    .interpolate_by("day")
                    .fill_null(strategy="forward")
                    .cast(pl.Int64)
                )
                for batch in batched(top_games, INTERPOLATION_BATCH_SIZE)
            ),
        ],
        how="horizontal",
    )
    LOGGER.info("Processed rankings data has shape %dx%d", *rankings_counts.shape)

    return rankings_counts


def process_collection_counts(
    ratings_file: os.PathLike,
    *,
    max_games: int | None = None,
    min_date: date | None = None,
) -> pl.DataFrame:
    """Process the collection counts from the ratings file."""

    ratings_file = Path(ratings_file).resolve()
    LOGGER.info("Processing collection data from <%s>", ratings_file)

    schema = {
        "bgg_id": pl.Int64,
        "updated_at": pl.Datetime,
    }

    collection_counts_by_day = (
        pl.scan_ndjson(ratings_file, schema=schema)
        .drop_nulls()
        .sort("bgg_id", "updated_at")
        .group_by_dynamic("updated_at", every="1d", group_by="bgg_id")
        .agg(pl.len().alias("num_collections"))
        .with_columns(
            pl.col("updated_at").dt.date().alias("day"),
            pl.col("num_collections").cum_sum().over("bgg_id"),
        )
        .collect()
    )
    LOGGER.info("Collection data has shape %dx%d", *collection_counts_by_day.shape)

    pivoted = collection_counts_by_day.pivot(
        values="num_collections",
        index="day",
        on="bgg_id",
    ).sort("day")
    LOGGER.info("Pivoted collection data has shape %dx%d", *pivoted.shape)

    top_games = (
        pivoted.select(pl.exclude("day").max())
        .transpose(
            include_header=True,
            header_name="bgg_id",
            column_names=("max_count",),
        )
        .cast(pl.Int32)
        .sort("max_count", descending=True)["bgg_id"]
    )
    if max_games:
        top_games = top_games[:max_games]
    top_games = top_games.sort().cast(pl.String)
    LOGGER.info("Using the %d top games", len(top_games))

    collection_counts = pivoted.lazy().select(
        "day",
        pl.col(*top_games).interpolate().fill_null(strategy="forward").cast(pl.Int64),
    )
    if min_date:
        collection_counts = collection_counts.filter(pl.col("day") >= min_date)
    result = collection_counts.collect()
    LOGGER.info("Processed collection data has shape %dx%d", *result.shape)

    return result


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Process rankings and collection counts",
    )
    parser.add_argument(
        "--rankings-dir",
        type=Path,
        default=BASE_DIR.parent / "bgg-ranking-historicals",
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
        "--max-games",
        type=int,
        help="Maximum number of games to process",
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
            max_games=args.max_games,
            min_ratings=args.min_ratings,
            progress_bar=args.progress_bar,
        )
        rankings_file = output_dir / "num_ratings.csv"
        LOGGER.info("Saving rankings counts to <%s>", rankings_file)
        rankings_counts.write_csv(rankings_file)

    ratings_file = Path(args.ratings_file).resolve()
    if ratings_file.is_file():
        collection_counts = process_collection_counts(
            ratings_file=ratings_file,
            max_games=args.max_games,
            min_date=args.min_date,
        )
        collection_file = output_dir / "num_collections.csv"
        LOGGER.info("Saving collection counts to <%s>", collection_file)
        collection_counts.write_csv(collection_file)

    LOGGER.info("Done.")


if __name__ == "__main__":
    _main()
