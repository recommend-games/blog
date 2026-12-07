"""Outputs for the article: CSV, main chart, era table, biggest effects, 2023 reviews.

Reads a results.json written by `python -m synthetic_control`. Reviews with a
poor fit or a short history stay in the CSV and the per-review table, but are
left out of every summary.
"""

import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import seaborn as sns
from matplotlib import dates as mdates
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter

from synthetic_control.data import DEFAULT_RANKINGS_DIR
from synthetic_control.table import result_table

LOGGER = logging.getLogger(__name__)

DEFAULT_RESAMPLES = 10_000
DEFAULT_SEED = 11
SIGNIFICANCE_LEVEL = 0.05
# Fewest placebo games for a placebo p-value: with n placebo games, the
# smallest p-value is 1 / (n + 1), below 0.05 only from 20 on
MIN_PLACEBO_GAMES = 20


@dataclass(frozen=True, kw_only=True)
class Era:
    name: str
    # First day after the era, None for the current one
    end: date | None = None
    # Still running, so its numbers can change
    preliminary: bool = False


ERAS = (
    Era(name="Paul & Quinns", end=date(2018, 11, 1)),
    Era(name="Quinns as editor", end=date(2024, 2, 1)),
    Era(name="Tom as editor", end=date(2026, 2, 1)),  # end is an estimate
    Era(name="No named editor", preliminary=True),
)

# Staff changes within an era, too recent for an era of their own, marked in the
# main chart
STAFF_CHANGES = ((date(2026, 10, 1), "Tom leaves"),)


def era_of(day: date) -> str:
    return next(era.name for era in ERAS if era.end is None or day < era.end)


def game_names(rankings_dir: os.PathLike) -> dict[int, str]:
    """Game names from the newest ranking snapshot and the newest data dump.

    The dump also lists unranked games; where both have a game, its name in the
    dump wins.
    """

    rankings_dir = Path(rankings_dir)
    files = [
        *sorted(rankings_dir.glob("*.csv"))[-1:],
        *sorted((rankings_dir / "dumps").glob("*.csv"))[-1:],
    ]
    if not files:
        raise FileNotFoundError(f"No ranking snapshots in <{rankings_dir}>")

    names: dict[int, str] = {}
    for file in files:
        rankings = pl.scan_csv(file)
        id_column, name_column = (
            ("ID", "Name")
            if "ID" in rankings.collect_schema().names()
            else ("id", "name")
        )
        names.update(
            rankings.select(id_column, name_column).collect().iter_rows()  # type: ignore[arg-type]
        )
        LOGGER.info("Read names from <%s>", file)
    return names


def load_results(
    results_path: os.PathLike,
    *,
    names: dict[int, str] | None = None,
) -> pl.DataFrame:
    """One row per review, with the game's name, era, placebo p-value and whether
    it counts for the summaries (no poor fit and no short history).

    Without names, or for a game without one, the name in the results is used
    (the game's name, or the video title in 2026 results written before the
    model looked up the names).
    """

    with Path(results_path).open() as file:
        results = json.load(file)

    names = names or {}
    rows = []
    for result in results:
        game = result["game_data"]
        review_date = date.fromisoformat(game["date_review"][:10])
        placebo_games = result.get("placebo_games")
        placebo_larger = result.get("placebo_larger_effect")
        rows.append(
            {
                "game": names.get(game["bgg_id"], game["name"]),
                "bgg_id": game["bgg_id"],
                "video_id": game.get("video_id"),
                "video_title": game.get("video_title") or game["name"],
                "review_date": review_date,
                "era": era_of(review_date),
                "num_ratings_before_review": result["num_ratings_before_review"],
                "new_ratings": result["new_ratings"],
                "new_ratings_predicted": result["new_ratings_predicted"],
                "susd_effect": result["susd_effect"],
                "susd_effect_rel": result["susd_effect_rel"],
                "fit_error": result.get("fit_error"),
                "poor_fit": result.get("poor_fit", False),
                "short_history": result.get("short_history", False),
                "placebo_games": placebo_games,
                "placebo_larger_effect": placebo_larger,
                # Share of the placebo games and the game itself with at least
                # the game's effect, only with enough placebo games
                "placebo_p_value": (
                    (placebo_larger + 1) / (placebo_games + 1)
                    if placebo_games is not None
                    and placebo_games >= MIN_PLACEBO_GAMES
                    and placebo_larger is not None
                    else None
                ),
                "plot_path_synthetic_control": result.get(
                    "plot_path_synthetic_control"
                ),
            }
        )

    return pl.DataFrame(
        rows,
        schema_overrides={
            "video_id": pl.String,
            "fit_error": pl.Float64,
            "placebo_games": pl.Int64,
            "placebo_larger_effect": pl.Int64,
            "placebo_p_value": pl.Float64,
            "plot_path_synthetic_control": pl.String,
        },
    ).with_columns(in_summary=~pl.col("poor_fit") & ~pl.col("short_history"))


def bootstrap_median(
    values: np.ndarray,
    *,
    resamples: int = DEFAULT_RESAMPLES,
    confidence: float = 0.95,
    rng: np.random.Generator,
) -> tuple[float, float]:
    """Interval for the median: resamples values with replacement and returns the
    bounds of the middle confidence share of the resampled medians."""

    samples = rng.choice(values, size=(resamples, len(values)), replace=True)
    tail = (1 - confidence) / 2
    low, high = np.quantile(np.median(samples, axis=1), [tail, 1 - tail])
    return float(low), float(high)


def era_permutation_test(
    effects: np.ndarray,
    eras: np.ndarray,
    *,
    permutations: int = DEFAULT_RESAMPLES,
    rng: np.random.Generator,
) -> float:
    """p-value for the eras having different median effects.

    The statistic is the sum over the eras of the number of reviews times the
    squared difference between the era's median and the overall median. Shuffles
    the era labels and returns the share of shuffles (counting the observed
    labels) with at least the observed statistic.
    """

    overall = np.median(effects)
    labels, counts = np.unique(eras, return_counts=True)

    def statistic(values: np.ndarray) -> np.ndarray:
        # values has one row per labelling, its columns sorted by era
        bounds = np.cumsum([0, *counts])
        return sum(
            count * (np.median(values[:, start:end], axis=1) - overall) ** 2
            for count, start, end in zip(counts, bounds[:-1], bounds[1:])
        )

    by_era = np.concatenate([effects[eras == label] for label in labels])
    observed = statistic(by_era.reshape(1, -1))[0]
    shuffled = rng.permuted(np.tile(by_era, (permutations, 1)), axis=1)
    return float((np.sum(statistic(shuffled) >= observed) + 1) / (permutations + 1))


def era_table(
    results: pl.DataFrame,
    *,
    resamples: int = DEFAULT_RESAMPLES,
    rng: np.random.Generator,
) -> pl.DataFrame:
    """Summary per era and for all reviews in the summaries."""

    summary = results.filter("in_summary")
    rows = []
    for name, era_results in (
        *((era.name, summary.filter(pl.col("era") == era.name)) for era in ERAS),
        ("All", summary),
    ):
        if era_results.is_empty():
            continue
        effects = era_results["susd_effect_rel"].to_numpy()
        low, high = bootstrap_median(effects, resamples=resamples, rng=rng)
        p_values = era_results["placebo_p_value"].drop_nulls()
        rows.append(
            {
                "era": name,
                "reviews": len(era_results),
                "median_effect_rel": float(np.median(effects)),
                "median_effect_rel_low": low,
                "median_effect_rel_high": high,
                "median_extra_ratings": float(
                    np.median(era_results["susd_effect"].to_numpy())
                ),
                "share_positive": float(np.mean(effects > 0)),
                "placebo_tested": len(p_values),
                "share_beat_placebos": (
                    float(np.mean(p_values.to_numpy() < SIGNIFICANCE_LEVEL))
                    if len(p_values)
                    else None
                ),
            }
        )
    return pl.DataFrame(rows)


def rolling_median(
    results: pl.DataFrame,
    *,
    window_days: int = 365,
    min_reviews: int = 10,
    resamples: int = 2_000,
    rng: np.random.Generator,
) -> pl.DataFrame:
    """Median effect of the reviews in a window centred on the first of each month,
    with a bootstrap interval; months with fewer than min_reviews are left out."""

    summary = results.filter("in_summary")
    days = summary["review_date"].to_numpy().astype("datetime64[D]")
    effects = summary["susd_effect_rel"].to_numpy()
    half_window = np.timedelta64(window_days // 2, "D")

    first = summary["review_date"].min()
    last = summary["review_date"].max()
    assert isinstance(first, date) and isinstance(last, date)
    months = pl.date_range(first.replace(day=1), last, interval="1mo", eager=True)

    rows = []
    for month in months:
        day = np.datetime64(month, "D")
        in_window = effects[(days >= day - half_window) & (days <= day + half_window)]
        if len(in_window) < min_reviews:
            continue
        low, high = bootstrap_median(in_window, resamples=resamples, rng=rng)
        rows.append(
            {
                "month": month,
                "reviews": len(in_window),
                "median": float(np.median(in_window)),
                "low": low,
                "high": high,
            }
        )
    return pl.DataFrame(rows)


def plot_trend(
    results: pl.DataFrame,
    rolling: pl.DataFrame,
    *,
    paths: tuple[os.PathLike, ...],
) -> None:
    """One dot per review in the summaries, the rolling median with its interval,
    and dashed lines at the staff changes."""

    sns.set_style("dark")
    summary = results.filter("in_summary")
    _, ax = plt.subplots(figsize=(10, 5))

    ax.axhline(0, color="grey", lw=1)
    ax.scatter(
        summary["review_date"],
        summary["susd_effect_rel"],
        s=16,
        color="purple",
        alpha=0.5,
        label="Review",
    )
    ax.fill_between(
        rolling["month"],
        rolling["low"],
        rolling["high"],
        color="crimson",
        alpha=0.2,
        label="95% interval",
    )
    ax.plot(
        rolling["month"],
        rolling["median"],
        color="crimson",
        lw=3,
        label="12-month median",
    )

    # Era labels above the plot area, at the start of each era. The first era
    # starts before the data: label it at the first review.
    first_review = summary["review_date"].min()
    assert isinstance(first_review, date)
    starts = [first_review, *(era.end for era in ERAS[:-1])]
    for start, era in zip(starts, ERAS, strict=True):
        assert start is not None
        if era is not ERAS[0]:
            ax.axvline(mdates.date2num(start), color="purple", linestyle="--", lw=1.5)
        ax.annotate(
            era.name + ("\n(preliminary)" if era.preliminary else ""),
            xy=(start, 1),
            xycoords=("data", "axes fraction"),
            xytext=(3, 3),
            textcoords="offset points",
            va="bottom",
            fontsize=9,
        )
    # Staff changes within an era at the bottom of the plot area, where there
    # are hardly any reviews
    for day, label in STAFF_CHANGES:
        ax.axvline(mdates.date2num(day), color="purple", linestyle=":", lw=1.5)
        ax.annotate(
            label,
            xy=(day, 0),
            xycoords=("data", "axes fraction"),
            xytext=(3, 3),
            textcoords="offset points",
            va="bottom",
            fontsize=9,
            rotation=90,
        )

    ax.yaxis.set_major_formatter(PercentFormatter(1.0))
    ax.set_ylabel("SU&SD effect (share of new ratings)")
    ax.set_title("The SU&SD effect over time", pad=32)
    ax.legend(loc="lower left")
    plt.tight_layout()
    for path in paths:
        plt.savefig(path, dpi=200)
        LOGGER.info("Saved the main chart to <%s>", path)
    plt.close()


def top_effects(
    results: pl.DataFrame,
    *,
    num: int = 10,
    min_new_ratings: int = 100,
) -> pl.DataFrame:
    """Largest relative effects among the reviews in the summaries with at least
    min_new_ratings new ratings after the review."""

    return (
        results.filter("in_summary", pl.col("new_ratings") >= min_new_ratings)
        .sort("susd_effect_rel", descending=True)
        .head(num)
    )


def compare_2023(
    results: pl.DataFrame,
    old_results_path: os.PathLike,
) -> pl.DataFrame:
    """The 2024 article's reviews next to the new results.

    The 2024 article counted collection items and used hand-picked dates, the new
    results count ratings from the date of the YouTube upload. Each old review is
    matched with the game's new review closest in time; old reviews without a
    new result have nulls.
    """

    old = load_results(old_results_path)
    rows = []
    for old_review in old.iter_rows(named=True):
        new_reviews = results.filter(pl.col("bgg_id") == old_review["bgg_id"])
        new_review = (
            min(
                new_reviews.iter_rows(named=True),
                key=lambda row: abs(row["review_date"] - old_review["review_date"]),
            )
            if not new_reviews.is_empty()
            else {}
        )
        rows.append(
            {
                "game": old_review["game"],
                "bgg_id": old_review["bgg_id"],
                "old_review_date": old_review["review_date"],
                "old_effect_rel": old_review["susd_effect_rel"],
                "review_date": new_review.get("review_date"),
                "susd_effect_rel": new_review.get("susd_effect_rel"),
                "in_summary": new_review.get("in_summary"),
                "placebo_p_value": new_review.get("placebo_p_value"),
            }
        )
    return pl.DataFrame(
        rows,
        schema_overrides={
            "review_date": pl.Date,
            "susd_effect_rel": pl.Float64,
            "in_summary": pl.Boolean,
            "placebo_p_value": pl.Float64,
        },
    )


def _percent(value: float | None, *, sign: bool = True) -> str:
    if value is None:
        return "–"
    return f"{value:+.1%}" if sign else f"{value:.0%}"


def _p_value(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}"


def _markdown(header: list[str], align: list[str], rows: list[list[str]]) -> str:
    return "\n".join(
        "| " + " | ".join(cells) + " |" for cells in (header, align, *rows)
    )


def _game(row: dict) -> str:
    return f"{{{{% game {row['bgg_id']} %}}}}{row['game']}{{{{% /game %}}}}"


def era_markdown(eras: pl.DataFrame, permutation_p_value: float) -> str:
    preliminary = {era.name for era in ERAS if era.preliminary}
    rows = [
        [
            row["era"] + (" *(preliminary)*" if row["era"] in preliminary else ""),
            str(row["reviews"]),
            f"**{_percent(row['median_effect_rel'])}**",
            (
                f"{_percent(row['median_effect_rel_low'])} to "
                f"{_percent(row['median_effect_rel_high'])}"
            ),
            f"{row['median_extra_ratings']:+.0f}",
            _percent(row["share_positive"], sign=False),
            _percent(row["share_beat_placebos"], sign=False),
        ]
        for row in eras.iter_rows(named=True)
    ]
    table = _markdown(
        [
            "Era",
            "Reviews",
            "Median effect",
            "95% interval",
            "Median extra ratings",
            "Positive",
            "Beat placebos",
        ],
        [":---", "---:", "---:", ":---:", "---:", "---:", "---:"],
        rows,
    )
    return (
        f"{table}\n\nPermutation test on the era labels: p = {permutation_p_value:.3f}"
    )


def top_effects_markdown(top: pl.DataFrame) -> str:
    rows = [
        [
            _game(row),
            row["review_date"].isoformat(),
            f"{row['new_ratings']:,}",
            f"{row['susd_effect']:+,}",
            f"**{_percent(row['susd_effect_rel'])}**",
            _p_value(row["placebo_p_value"]),
        ]
        for row in top.iter_rows(named=True)
    ]
    return _markdown(
        ["Game", "Review", "New ratings", "Extra ratings", "SU&SD effect", "Placebo p"],
        [":---", ":---:", "---:", "---:", "---:", "---:"],
        rows,
    )


def compare_2023_markdown(comparison: pl.DataFrame) -> str:
    rows = [
        [
            _game(row),
            row["old_review_date"].isoformat(),
            _percent(row["old_effect_rel"]),
            row["review_date"].isoformat() if row["review_date"] else "–",
            _percent(row["susd_effect_rel"])
            + ("" if row["in_summary"] in (True, None) else " (flagged)"),
            _p_value(row["placebo_p_value"]),
        ]
        for row in comparison.iter_rows(named=True)
    ]
    return _markdown(
        ["Game", "2024 date", "2024 effect", "Review", "New effect", "Placebo p"],
        [":---", ":---:", "---:", ":---:", "---:", "---:"],
        rows,
    )


CSV_COLUMNS = (
    "game",
    "bgg_id",
    "video_id",
    "video_title",
    "review_date",
    "era",
    "num_ratings_before_review",
    "new_ratings",
    "new_ratings_predicted",
    "susd_effect",
    "susd_effect_rel",
    "fit_error",
    "poor_fit",
    "short_history",
    "placebo_games",
    "placebo_larger_effect",
    "placebo_p_value",
)


def _main():
    import argparse

    parser = argparse.ArgumentParser(description="Write the outputs for the article")
    parser.add_argument(
        "results_path",
        nargs="?",
        type=Path,
        default=Path("results-2026/results.json"),
        help="Results file (default: results-2026/results.json)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Where to write the outputs (default: next to the results file)",
    )
    parser.add_argument(
        "--rankings-dir",
        type=Path,
        default=DEFAULT_RANKINGS_DIR,
        help="Ranking snapshots, for the game names",
    )
    parser.add_argument(
        "--old-results",
        type=Path,
        default=Path("results/results.json"),
        help="The 2024 article's results (default: results/results.json)",
    )
    parser.add_argument(
        "--min-new-ratings",
        type=int,
        default=100,
        help="Minimum new ratings for the biggest effects (default: 100)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed for the bootstrap and the permutations (default: {DEFAULT_SEED})",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stdout,
    )

    output_dir = args.output_dir or args.results_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    results = load_results(args.results_path, names=game_names(args.rankings_dir))
    LOGGER.info(
        "Read %d reviews, %d of them in the summaries",
        len(results),
        results["in_summary"].sum(),
    )

    csv_path = output_dir / "susd_effect.csv"
    results.select(CSV_COLUMNS).write_csv(csv_path)
    LOGGER.info("Saved the results to <%s>", csv_path)

    (output_dir / "reviews.md").write_text(result_table(results) + "\n")

    rolling = rolling_median(results, rng=rng)
    plot_trend(
        results,
        rolling,
        paths=(
            output_dir / "susd_effect_trend.svg",
            output_dir / "susd_effect_trend.png",
        ),
    )

    summary = results.filter("in_summary")
    permutation_p_value = era_permutation_test(
        summary["susd_effect_rel"].to_numpy(),
        summary["era"].to_numpy(),
        rng=rng,
    )
    eras = era_table(results, rng=rng)
    (output_dir / "eras.md").write_text(era_markdown(eras, permutation_p_value) + "\n")

    top = top_effects(results, min_new_ratings=args.min_new_ratings)
    (output_dir / "top_effects.md").write_text(top_effects_markdown(top) + "\n")

    comparison = compare_2023(results, args.old_results)
    (output_dir / "reviews_2023.md").write_text(
        compare_2023_markdown(comparison) + "\n"
    )

    LOGGER.info("Saved the tables to <%s>", output_dir)


if __name__ == "__main__":
    _main()
