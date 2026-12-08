import argparse
import dataclasses
import json
import logging
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from synthetic_control import init_logging
from synthetic_control.data import DEFAULT_RANKINGS_DIR, load_counts
from synthetic_control.models import FitChecks
from synthetic_control.outputs import game_names
from synthetic_control.plots import process_game
from synthetic_control.reviews import REVIEWS_2023, load_reviews

LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = "./results-2026"
DEFAULT_RANDOM_SEED = 11
DEFAULT_CHECKS = FitChecks()


def _arg_parse():
    parser = argparse.ArgumentParser(description="Synthetic Control")
    parser.add_argument(
        "--mode",
        type=str,
        choices=("collections", "ratings"),
        default="ratings",
        help="Mode to run the experiment in (default: ratings)",
    )
    parser.add_argument(
        "--videos-file",
        type=Path,
        default=PROJECT_DIR / "videos" / "shutupandsitdown.csv",
        help="Video table with the selected reviews (include is true)",
    )
    parser.add_argument(
        "--reviews-2023",
        action="store_true",
        help="Only run the 22 reviews from the 2024 article instead of the video table",
    )
    parser.add_argument(
        "--random-seed",
        type=int,
        default=DEFAULT_RANDOM_SEED,
        help=f"Random seed for reproducibility (default: {DEFAULT_RANDOM_SEED})",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default="./data",
        help="Directory to read the data from",
    )
    parser.add_argument(
        "--rankings-dir",
        type=Path,
        default=DEFAULT_RANKINGS_DIR,
        help="Ranking snapshots, for the game names",
    )
    parser.add_argument(
        "--days-before",
        type=int,
        default=90,
    )
    parser.add_argument(
        "--days-after",
        type=int,
        default=60,
    )
    parser.add_argument(
        "--match-trend",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Also draw control games by their trend before the review "
        "(share of their increase in the second half, default: on)",
    )
    parser.add_argument(
        "--min-effective-controls",
        type=float,
        default=1.0,
        help="Spread the weights over at least this effective number of control games, "
        "1 / sum(weights**2) (default: 1, no constraint)",
    )
    parser.add_argument(
        "--max-fit-error",
        type=float,
        default=DEFAULT_CHECKS.max_fit_error,
        help="Flag a poor fit above this fit error (RMSE of the daily rates before the "
        f"review, relative to the game's mean daily rate, default: "
        f"{DEFAULT_CHECKS.max_fit_error})",
    )
    parser.add_argument(
        "--min-fit-error",
        type=float,
        default=DEFAULT_CHECKS.min_fit_error,
        help="Flag a poor fit only if the RMSE of the daily rates is also more than "
        f"this many ratings per day (default: {DEFAULT_CHECKS.min_fit_error})",
    )
    parser.add_argument(
        "--min-history-days",
        type=int,
        default=DEFAULT_CHECKS.min_history_days,
        help="Flag a short history if the game has counts on fewer days before the "
        f"review (default: {DEFAULT_CHECKS.min_history_days})",
    )
    parser.add_argument(
        "--max-count-gap",
        type=float,
        default=DEFAULT_CHECKS.max_count_gap,
        help="Flag a poor fit of the counts if the RMSE of the gap between the game's and "
        "the synthetic count before the review is more than this times the game's "
        f"increase over that time (default: {DEFAULT_CHECKS.max_count_gap})",
    )
    parser.add_argument(
        "--few-controls-below",
        type=float,
        default=DEFAULT_CHECKS.few_controls_below,
        help="Flag few control games below this effective number of control games "
        f"(default: {DEFAULT_CHECKS.few_controls_below})",
    )
    parser.add_argument(
        "--min-count-gap",
        type=float,
        default=DEFAULT_CHECKS.min_count_gap,
        help="Flag a poor fit of the counts only if the gap is also more than this "
        f"many ratings (default: {DEFAULT_CHECKS.min_count_gap})",
    )
    parser.add_argument(
        "--placebo",
        type=int,
        action="append",
        default=[],
        metavar="BGG_ID",
        help="Run the placebo test for this reviewed game (repeat for several games)",
    )
    parser.add_argument(
        "--placebo-all",
        action="store_true",
        help="Run the placebo test for every review",
    )
    parser.add_argument(
        "--placebo-games",
        type=int,
        default=128,
        help="Number of placebo games without flags to compare the effect to "
        "(placebo games get the same flags as reviews)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for plots and results (results/ holds the 2024 article's)",
    )
    parser.add_argument(
        "--plot-dir",
        type=str,
        help="Directory to save the plots to (default: the output directory)",
    )
    parser.add_argument(
        "--results-path",
        type=str,
        help="Path to save the results to (default: results.json in the output directory)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="Number of reviews to process in parallel (default: 1, 0 for one per CPU)",
    )
    parser.add_argument(
        "--verbose",
        action="count",
        default=0,
        help="Verbosity level (repeat for more verbosity)",
    )
    return parser.parse_args()


def _default(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, np.int_):
        return int(obj)
    raise TypeError("Type not serializable")


def _main():
    args = _arg_parse()

    log_level = logging.DEBUG if args.verbose > 0 else logging.INFO
    init_logging(log_level)

    LOGGER.info(args)

    data_dir = Path(args.data_dir).resolve()
    values = "num_collections" if args.mode == "collections" else "num_ratings"
    data_path = data_dir / f"{values}.parquet"
    LOGGER.info("Reading data from <%s>", data_path)
    data = load_counts(data_path)

    output_dir = Path(args.output_dir)
    plot_dir = Path(args.plot_dir or output_dir).resolve()
    plot_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving plots to <%s>", plot_dir)

    results_path = Path(args.results_path or output_dir / "results.json").resolve()
    results_path.parent.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving results to <%s>", results_path)

    if args.reviews_2023:
        reviews = REVIEWS_2023
        LOGGER.info("Using the %d reviews from the 2024 article", len(reviews))
    else:
        reviews = load_reviews(args.videos_file, names=game_names(args.rankings_dir))
        LOGGER.info("Using %d reviews from <%s>", len(reviews), args.videos_file)

    unknown_placebo_ids = set(args.placebo) - {game.bgg_id for game in reviews}
    if unknown_placebo_ids:
        raise ValueError(f"Not a reviewed game: {sorted(unknown_placebo_ids)}")

    # Reviewed games got the treatment themselves, so they aren't control games
    reviewed_ids = {game.bgg_id for game in reviews} | {
        game.bgg_id for game in load_reviews(args.videos_file)
    }
    LOGGER.info("Excluding %d reviewed games from the controls", len(reviewed_ids))

    first_day, last_day = (
        data.select(
            pl.col("day").min().alias("first_day"),
            pl.col("day").max().alias("last_day"),
        )
        .collect()
        .row(0)
    )
    LOGGER.info("Data covers %s to %s", first_day, last_day)

    tasks = []

    # Seeds by position in the list of all reviews, so they don't depend on the data
    for random_seed, game in enumerate(reviews, start=args.random_seed):
        game = replace(
            game,
            days_before=args.days_before,
            days_after=args.days_after,
        )
        if (
            game.date_review - timedelta(days=game.days_before) < first_day
            or game.date_review + timedelta(days=game.days_after) > last_day
        ):
            LOGGER.info("Window outside the data, skipping game %s", game)
            continue

        tasks.append(
            {
                "rating_data": data,
                "game": game,
                "values": values,
                "plot_dir": plot_dir,
                "exclude_ids": reviewed_ids,
                "match_trend": args.match_trend,
                "min_effective_controls": args.min_effective_controls,
                "checks": FitChecks(
                    max_fit_error=args.max_fit_error,
                    min_fit_error=args.min_fit_error,
                    min_history_days=args.min_history_days,
                    max_count_gap=args.max_count_gap,
                    min_count_gap=args.min_count_gap,
                    few_controls_below=args.few_controls_below,
                ),
                "placebo_games": (
                    args.placebo_games
                    if args.placebo_all or game.bgg_id in args.placebo
                    else 0
                ),
                # "y_label": "Num Collections" if args.mode == "collections" else "Num Ratings",
                "rng": np.random.default_rng(random_seed),
            }
        )

    jobs = args.jobs or os.process_cpu_count() or 1
    if jobs == 1:
        game_results = [process_game(**task) for task in tasks]
    else:
        LOGGER.info("Processing %d reviews in %d processes", len(tasks), jobs)
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=init_logging,
            initargs=(log_level,),
        ) as executor:
            futures = [executor.submit(process_game, **task) for task in tasks]
            game_results = [future.result() for future in futures]

    results = []
    for result in game_results:
        if result is None:
            continue
        game = result.game_data
        # Only among the reviews of this run: the 2024 article's reviews are in the
        # video table too, with other dates
        other_review_in_window = any(
            other.bgg_id == game.bgg_id
            and (other.video_id, other.date_review) != (game.video_id, game.date_review)
            and game.date_review - timedelta(days=game.days_before)
            <= other.date_review
            <= game.date_review + timedelta(days=game.days_after)
            for other in reviews
        )
        if other_review_in_window:
            LOGGER.warning("Another review of the same game in the window of %s", game)
        results.append(
            replace(
                result,
                other_review_in_window=other_review_in_window,
                **{
                    field: Path(path).relative_to(results_path.parent, walk_up=True)
                    for field in (
                        "plot_path_ratings",
                        "plot_path_synthetic_control",
                        "plot_path_effect",
                        "plot_path_placebo",
                    )
                    if (path := getattr(result, field)) is not None
                },
            )
        )

    LOGGER.info(
        "Saving results for %d of %d reviews to <%s>",
        len(results),
        len(reviews),
        results_path,
    )
    results_dict = [dataclasses.asdict(result) for result in results]
    with results_path.open("w") as file:
        json.dump(
            results_dict,
            file,
            indent=4,
            default=_default,
        )


if __name__ == "__main__":
    _main()
