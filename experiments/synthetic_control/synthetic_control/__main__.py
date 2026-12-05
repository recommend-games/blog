import argparse
import dataclasses
import json
import logging
import sys
import time
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import numpy as np

from synthetic_control.data import load_counts
from synthetic_control.plots import process_game
from synthetic_control.reviews import REVIEWS

LOGGER = logging.getLogger(__name__)
DEFAULT_OUTPUT_DIR = "./results-2026"


def _arg_parse():
    parser = argparse.ArgumentParser(description="Synthetic Control")
    parser.add_argument(
        "--mode",
        type=str,
        choices=("collections", "ratings"),
        default="collections",
        help="Mode to run the experiment in",
    )
    parser.add_argument(
        "--random-seed",
        type=int,
        help="Random seed for reproducibility",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default="./data",
        help="Directory to read the data from",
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
        "--threshold-rmse-slsqp",
        type=float,
        default=0.03,
        help="Threshold of normalised RMSE to use SLSQP model, else use ridge regression",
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
        "--placebo-games",
        type=int,
        default=128,
        help="Number of control games to run the placebo test for",
    )
    parser.add_argument(
        "--placebo-max-error",
        type=float,
        default=0.01,
        help="Ignore placebo games whose normalised RMSE before the review is above this",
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

    logging.basicConfig(
        level=logging.DEBUG if args.verbose > 0 else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stdout,
    )

    LOGGER.info(args)

    data_dir = Path(args.data_dir).resolve()
    data_file = (
        "num_collections.csv" if args.mode == "collections" else "num_ratings.csv"
    )
    data_path = data_dir / data_file
    LOGGER.info("Reading data from <%s>", data_path)
    data = load_counts(data_path)
    LOGGER.info("Loaded data with shape %dx%d", *data.shape)

    output_dir = Path(args.output_dir)
    plot_dir = Path(args.plot_dir or output_dir).resolve()
    plot_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving plots to <%s>", plot_dir)

    results_path = Path(args.results_path or output_dir / "results.json").resolve()
    results_path.parent.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Saving results to <%s>", results_path)

    unknown_placebo_ids = set(args.placebo) - {game.bgg_id for game in REVIEWS}
    if unknown_placebo_ids:
        raise ValueError(f"Not a reviewed game: {sorted(unknown_placebo_ids)}")

    results = []
    main_seed = args.random_seed or time.time_ns()

    for random_seed, game in enumerate(REVIEWS, start=main_seed):
        game = replace(
            game,
            days_before=args.days_before,
            days_after=args.days_after,
        )
        LOGGER.info("Processing game %s", game)

        result = process_game(
            rating_data=data,
            game=game,
            plot_dir=plot_dir,
            threshold_rmse_slsqp=args.threshold_rmse_slsqp,
            placebo_games=args.placebo_games if game.bgg_id in args.placebo else 0,
            placebo_max_error=args.placebo_max_error,
            # y_label="Num Collections" if args.mode == "collections" else "Num Ratings",
            rng=np.random.default_rng(random_seed),
        )
        results.append(
            replace(
                result,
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

    LOGGER.info("Saving results for %d games to <%s>", len(results), results_path)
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
