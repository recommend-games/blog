"""Outputs for the article: CSV, main chart, era table, biggest effects, 2023 reviews.

Reads a results.json written by `python -m synthetic_control`. Reviews with any of
the flags in EXCLUSIONS stay in the CSV and the per-review table, with the reasons
in the column exclusion, but are left out of every summary.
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
from matplotlib.axes import Axes
from matplotlib.collections import PathCollection
from matplotlib.legend import Legend
from matplotlib.ticker import (
    FixedLocator,
    FuncFormatter,
    NullFormatter,
    NullLocator,
    PercentFormatter,
)
from scipy.stats import norm, spearmanr
from scipy.stats import t as t_dist

from synthetic_control.data import DEFAULT_RANKINGS_DIR
from synthetic_control.table import result_table

LOGGER = logging.getLogger(__name__)

DEFAULT_RESAMPLES = 10_000
DEFAULT_SEED = 11
SIGNIFICANCE_LEVEL = 0.05
# Fewest placebo games for a placebo p-value: with n placebo games, the
# smallest p-value is 1 / (n + 1), below 0.05 only from 20 on
MIN_PLACEBO_GAMES = 20
# Window of the rolling shares in the main chart: with about 10 reviews a year in
# the summaries, a shorter one often holds too few reviews
ROLLING_WINDOW_MONTHS = 24
# Window of the rolling medians in the views chart: with all reviews, there are
# about 20 a year
VIEWS_WINDOW_MONTHS = 12

# Flags in results.json that leave a review out of the summaries, with the reason
# in the outputs, see plots.process_game and __main__
EXCLUSIONS = (
    ("poor_fit", "poor fit"),
    ("short_history", "short history"),
    ("poor_count_fit", "poor fit of the counts"),
    ("few_controls", "few control games"),
    ("other_review_in_window", "another review in the window"),
)


@dataclass(frozen=True, kw_only=True)
class Era:
    name: str
    # First day after the era, None for the current one
    end: date | None = None
    # Still running, so its numbers can change
    preliminary: bool = False
    # Label in the charts at the era's start (default: its name)
    chart_label: str | None = None


# By the team, Matt was there throughout (his first post on the website is from
# 2013): Paul left in October 2018 (last post 2018-10-08, resigned as director
# 2018-10-31), Tom's first post is from 2020-05-20, Quinns scaled down at the
# start of 2024 ("Quinns Quest" post on 2024-02-01) and Tom left at the end of
# September 2026. The last era is too short for a row in the era table, so the
# charts only mark its start
ERAS = (
    Era(name="Quinns, Paul & Matt", end=date(2018, 11, 1)),
    Era(name="Quinns & Matt", end=date(2020, 5, 20)),
    Era(name="Quinns, Matt & Tom", end=date(2024, 2, 1)),
    Era(name="Matt & Tom", end=date(2026, 10, 1)),
    Era(name="Matt", preliminary=True, chart_label="Tom leaves"),
)
# Eras with fewer reviews in the summaries get no row in the era table and stay
# out of the permutation test (they still count for all reviews)
MIN_ERA_REVIEWS = 5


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
    """One row per review, with the game's name, era, placebo p-values, the reasons
    it's left out of the summaries (any flag, see EXCLUSIONS) and whether it
    counts for them.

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
        has_p_value = (
            placebo_games is not None
            and placebo_games >= MIN_PLACEBO_GAMES
            and placebo_larger is not None
        )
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
                "fit_error_ratings": result.get("fit_error_ratings"),
                "growth_ratio": result.get("growth_ratio"),
                "count_gap": result.get("count_gap"),
                "count_gap_ratings": result.get("count_gap_ratings"),
                "effective_controls": result.get("effective_controls"),
                **{flag: result.get(flag, False) for flag, _ in EXCLUSIONS},
                "exclusion": ", ".join(
                    reason for flag, reason in EXCLUSIONS if result.get(flag, False)
                ),
                "placebo_games": placebo_games,
                "placebo_larger_effect": placebo_larger,
                # Share of the placebo games and the game itself with at least
                # the game's effect, only with enough placebo games
                "placebo_p_value": (
                    (placebo_larger + 1) / (placebo_games + 1) if has_p_value else None
                ),
                # The same for at most the game's effect: the placebo games
                # with a smaller effect (ties are as good as impossible, the
                # placebo effects aren't whole numbers)
                "placebo_p_value_lower": (
                    (placebo_games - placebo_larger + 1) / (placebo_games + 1)
                    if has_p_value
                    else None
                ),
                "plot_path_synthetic_control": result.get(
                    "plot_path_synthetic_control"
                ),
                "plot_path_placebo": result.get("plot_path_placebo"),
            }
        )

    return pl.DataFrame(
        rows,
        schema_overrides={
            "video_id": pl.String,
            "susd_effect_rel": pl.Float64,
            "fit_error": pl.Float64,
            "fit_error_ratings": pl.Float64,
            "growth_ratio": pl.Float64,
            "count_gap": pl.Float64,
            "count_gap_ratings": pl.Float64,
            "effective_controls": pl.Float64,
            "placebo_games": pl.Int64,
            "placebo_larger_effect": pl.Int64,
            "placebo_p_value": pl.Float64,
            "placebo_p_value_lower": pl.Float64,
            "plot_path_synthetic_control": pl.String,
            "plot_path_placebo": pl.String,
        },
    ).with_columns(
        # Without a predicted increase, there's no relative effect
        in_summary=(pl.col("exclusion") == "") & pl.col("susd_effect_rel").is_not_null()
    )


def load_views(videos_file: os.PathLike) -> pl.DataFrame:
    """Views (when the video table was built, so older videos had longer to
    collect them), length in minutes and the page on the SU&SD website of
    every video in the video table."""

    return pl.read_csv(
        Path(videos_file),
        columns=["video_id", "view_count", "duration_s", "website_url"],
    ).select(
        pl.col("video_id").cast(pl.String),
        pl.col("view_count").cast(pl.Int64).alias("views"),
        (pl.col("duration_s") / 60).alias("duration_minutes"),
        pl.col("website_url").cast(pl.String),
    )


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
        if len(era_results) < (MIN_ERA_REVIEWS if name != "All" else 1):
            continue
        effects = era_results["susd_effect_rel"].to_numpy()
        low, high = bootstrap_median(effects, resamples=resamples, rng=rng)
        tested = era_results.drop_nulls("placebo_p_value")
        above = tested["placebo_p_value"].to_numpy() < SIGNIFICANCE_LEVEL
        below = tested["placebo_p_value_lower"].to_numpy() < SIGNIFICANCE_LEVEL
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
                "placebo_tested": len(tested),
                # Effect larger (smaller) than nearly all placebo effects
                "share_above_placebos": float(np.mean(above)) if len(tested) else None,
                "share_below_placebos": float(np.mean(below)) if len(tested) else None,
                "share_either": float(np.mean(above | below)) if len(tested) else None,
            }
        )
    return pl.DataFrame(rows)


def wilson_interval(
    successes: int, total: int, *, confidence: float = 0.95
) -> tuple[float, float]:
    """Wilson score interval for a share of successes."""

    z = float(norm.ppf(1 - (1 - confidence) / 2))
    share = successes / total
    centre = (share + z**2 / (2 * total)) / (1 + z**2 / total)
    half = (
        z
        * np.sqrt(share * (1 - share) / total + z**2 / (4 * total**2))
        / (1 + z**2 / total)
    )
    return float(centre - half), float(centre + half)


def rolling_significance(
    results: pl.DataFrame,
    *,
    window_months: int = ROLLING_WINDOW_MONTHS,
    min_reviews: int = 10,
) -> pl.DataFrame:
    """Shares of the reviews with significantly more and significantly fewer
    ratings in a window centred on the first of each month, with Wilson
    intervals; null for months with fewer than min_reviews placebo-tested
    reviews."""

    tested = results.filter("in_summary").drop_nulls("placebo_p_value")
    days = tested["review_date"].to_numpy().astype("datetime64[D]")
    above = tested["placebo_p_value"].to_numpy() < SIGNIFICANCE_LEVEL
    below = tested["placebo_p_value_lower"].to_numpy() < SIGNIFICANCE_LEVEL
    half_window = np.timedelta64(round(window_months * 365.25 / 12 / 2), "D")

    first = tested["review_date"].min()
    last = tested["review_date"].max()
    assert isinstance(first, date) and isinstance(last, date)
    months = pl.date_range(first.replace(day=1), last, interval="1mo", eager=True)

    rows = []
    for month in months:
        day = np.datetime64(month, "D")
        in_window = (days >= day - half_window) & (days <= day + half_window)
        total = int(in_window.sum())
        row: dict[str, object] = {"month": month, "reviews": total}
        if total >= min_reviews:
            for name, significant in (("above", above), ("below", below)):
                successes = int(significant[in_window].sum())
                low, high = wilson_interval(successes, total)
                row |= {
                    f"share_{name}": successes / total,
                    f"{name}_low": low,
                    f"{name}_high": high,
                }
        rows.append(row)
    return pl.DataFrame(
        rows,
        schema={
            "month": pl.Date,
            "reviews": pl.Int64,
            **{
                f"{prefix}{name}{suffix}": pl.Float64
                for name in ("above", "below")
                for prefix, suffix in (("share_", ""), ("", "_low"), ("", "_high"))
            },
        },
    )


# Colours of the reviews by their placebo test: the effect on the ratings is
# larger (smaller) than nearly all placebo effects, or neither
SIGNIFICANCE_COLOURS = {
    # Okabe-Ito bluish green and vermillion: green for more, red for fewer, and
    # apart for colour-blind readers too
    "Significantly more ratings": "#009E73",
    "Significantly fewer ratings": "#D55E00",
    "No significant effect": "grey",
}
SIGNIFICANCE_TITLE = "Effect of the review\n(placebo test)"


def with_significance(results: pl.DataFrame) -> pl.DataFrame:
    """Adds the column significance: the review's placebo test result, see
    SIGNIFICANCE_COLOURS."""

    more, fewer, neither = SIGNIFICANCE_COLOURS
    return results.with_columns(
        significance=pl.when(pl.col("placebo_p_value") < SIGNIFICANCE_LEVEL)
        .then(pl.lit(more))
        .when(pl.col("placebo_p_value_lower") < SIGNIFICANCE_LEVEL)
        .then(pl.lit(fewer))
        .otherwise(pl.lit(neither))
    )


def _mark_eras(ax: Axes, first_review: date, *, labels: bool) -> None:
    """Dashed lines between the eras, with labels the eras' names (or their
    chart labels) above the plot area."""

    starts = [first_review, *(era.end for era in ERAS[:-1])]
    for start, era in zip(starts, ERAS, strict=True):
        assert start is not None
        if era is not ERAS[0]:
            ax.axvline(mdates.date2num(start), color="purple", linestyle="--", lw=1.5)
        if labels and era.chart_label:
            # An event rather than an era: along the line, inside the plot area
            ax.annotate(
                era.chart_label,
                xy=(start, 1),
                xycoords=("data", "axes fraction"),
                xytext=(-3, -4),
                textcoords="offset points",
                ha="right",
                va="top",
                rotation=90,
                fontsize=9,
            )
        elif labels:
            ax.annotate(
                era.name,
                xy=(start, 1),
                xycoords=("data", "axes fraction"),
                xytext=(3, 3),
                textcoords="offset points",
                va="bottom",
                fontsize=9,
            )


# Dot area in points² per view: the median review (about 200,000 views) gets
# about the size of a plain dot
VIEWS_PER_POINT = 10_000
VIEWS_LEGEND = (100_000, 500_000, 2_000_000)


def _dot_sizes(views: pl.Series) -> np.ndarray:
    """Dot areas proportional to the views (a small dot without views)."""

    return np.maximum(views.fill_null(0).to_numpy() / VIEWS_PER_POINT, 4)


def _views_label(views: float) -> str:
    """Rounded views: 192k, 2.1M."""

    return f"{views / 1e6:.2g}M" if views >= 1e6 else f"{round(views / 1e3):,}k"


def _scatter_reviews(
    ax: Axes,
    reviews: pl.DataFrame,
    x: str,
    y: str,
    *,
    left_out: bool = False,
) -> None:
    """One dot per review in the summaries, coloured by its placebo test, its
    area by the video's views; with left_out, the reviews left out of the
    summaries too, as rings."""

    reviews = with_significance(reviews)
    if left_out:
        others = reviews.filter(~pl.col("in_summary"))
        ax.scatter(
            others[x],
            others[y],
            s=_dot_sizes(others["views"]),
            facecolors="none",
            edgecolors="grey",
            linewidths=0.8,
            alpha=0.7,
            label=f"Left out of the summaries ({len(others)})",
        )
    summary = reviews.filter("in_summary")
    for significance, colour in SIGNIFICANCE_COLOURS.items():
        significance_reviews = summary.filter(pl.col("significance") == significance)
        ax.scatter(
            significance_reviews[x],
            significance_reviews[y],
            s=_dot_sizes(significance_reviews["views"]),
            color=colour,
            alpha=0.6,
            edgecolors="white",
            linewidths=0.5,
            label=f"{significance} ({len(significance_reviews)})",
        )


def _review_legends(ax: Axes, *, sizes_ax: Axes | None = None) -> Legend:
    """The legend of ax's dots (and lines) at the top right of ax, the dot
    sizes at the bottom right of sizes_ax (default: ax). Returns the first
    legend, which savefig needs to know about (bbox_extra_artists)."""

    legend = ax.legend(
        title=SIGNIFICANCE_TITLE, loc="upper left", bbox_to_anchor=(1.01, 1)
    )
    # The dots in the legend get one size, the sizes have their own legend
    for handle in legend.legend_handles:
        if isinstance(handle, PathCollection):
            handle.set_sizes([30])
    ax.add_artist(legend)

    sizes_ax = sizes_ax or ax
    handles = [
        sizes_ax.scatter(
            [],
            [],
            s=views / VIEWS_PER_POINT,
            color="grey",
            alpha=0.6,
            edgecolors="white",
            linewidths=0.5,
            label=_views_label(views),
        )
        for views in VIEWS_LEGEND
    ]
    sizes_ax.legend(
        handles=handles,
        title="YouTube views",
        labelspacing=1.5,
        borderpad=1,
        loc="lower left",
        bbox_to_anchor=(1.01, 0),
    )
    return legend


def _effect_axis(ax: Axes) -> None:
    """The effect relative to the prediction on a log scale of actual /
    predicted new ratings, so that half and twice the prediction are equally far
    from it."""

    ax.set_yscale("log")
    ax.yaxis.set_major_locator(FixedLocator([0.5, 0.75, 1, 1.5, 2, 4, 8, 16]))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda ratio, _: f"{ratio - 1:+.0%}".replace("+0%", "0%"))
    )
    ax.set_ylabel("SU&SD effect\n(relative to the predicted new ratings)")


def _save(fig, paths: tuple[os.PathLike, ...], legends: list[Legend], name: str):
    fig.tight_layout()
    for path in paths:
        # The tight box leaves out legends added as artists unless named
        fig.savefig(
            path,
            dpi=200,
            bbox_inches="tight",
            bbox_extra_artists=[*fig.get_default_bbox_extra_artists(), *legends],
        )
        LOGGER.info("Saved the %s to <%s>", name, path)
    plt.close(fig)


def plot_trend(
    results: pl.DataFrame,
    rolling: pl.DataFrame,
    *,
    paths: tuple[os.PathLike, ...],
) -> None:
    """Top: one dot per review in the summaries, coloured by its placebo test,
    its area by the video's views. Bottom: the rolling shares of reviews with
    significantly more and significantly fewer ratings, against what chance
    alone gives. Both with the eras."""

    sns.set_style("dark")
    summary = results.filter("in_summary").with_columns(
        effect_ratio=1 + pl.col("susd_effect_rel")
    )
    fig, (ax_effects, ax_shares) = plt.subplots(
        2,
        1,
        figsize=(11, 8),
        sharex=True,
        gridspec_kw={"height_ratios": [3, 2]},
    )
    first_review = summary["review_date"].min()
    assert isinstance(first_review, date)

    ax_effects.axhline(1, color="grey", lw=1)
    _scatter_reviews(ax_effects, summary, "review_date", "effect_ratio")
    _mark_eras(ax_effects, first_review, labels=True)
    _effect_axis(ax_effects)
    ax_effects.set_title("The SU&SD effect over time", pad=32)
    legend = _review_legends(ax_effects)

    # Months with too few reviews are NaN, which leaves gaps in the lines and the
    # intervals instead of bridging them
    months = rolling["month"].to_numpy()
    for name, (label, colour) in zip(
        ("above", "below"), list(SIGNIFICANCE_COLOURS.items())[:2], strict=True
    ):
        ax_shares.fill_between(
            months,
            rolling[f"{name}_low"].to_numpy(),
            rolling[f"{name}_high"].to_numpy(),
            color=colour,
            alpha=0.15,
        )
        ax_shares.plot(
            months, rolling[f"share_{name}"].to_numpy(), color=colour, lw=3, label=label
        )
    ax_shares.axhline(
        SIGNIFICANCE_LEVEL,
        color="black",
        linestyle="--",
        lw=1,
        label=f"By chance alone ({SIGNIFICANCE_LEVEL:.0%})",
    )
    _mark_eras(ax_shares, first_review, labels=False)
    ax_shares.set_ylim(0, 1)
    ax_shares.yaxis.set_major_formatter(PercentFormatter(1.0))
    ax_shares.set_ylabel(f"Share of reviews\n({ROLLING_WINDOW_MONTHS}-month window)")
    ax_shares.legend(
        title="95% intervals shaded", loc="center left", bbox_to_anchor=(1.01, 0.5)
    )

    _save(fig, paths, [legend], "main chart")


def rolling_median(
    reviews: pl.DataFrame,
    column: str,
    *,
    window_months: int = VIEWS_WINDOW_MONTHS,
    min_reviews: int = 5,
) -> pl.DataFrame:
    """Median of a column over the reviews in a window centred on the first of
    each month; null for months with fewer than min_reviews reviews."""

    reviews = reviews.drop_nulls(column)
    days = reviews["review_date"].to_numpy().astype("datetime64[D]")
    values = reviews[column].to_numpy()
    half_window = np.timedelta64(round(window_months * 365.25 / 12 / 2), "D")
    first = reviews["review_date"].min()
    last = reviews["review_date"].max()
    assert isinstance(first, date) and isinstance(last, date)
    months = pl.date_range(first.replace(day=1), last, interval="1mo", eager=True)
    medians = []
    for month in months:
        day = np.datetime64(month, "D")
        in_window = (days >= day - half_window) & (days <= day + half_window)
        medians.append(
            float(np.median(values[in_window]))
            if in_window.sum() >= min_reviews
            else None
        )
    return pl.DataFrame(
        {"month": months, "median": medians},
        schema={"month": pl.Date, "median": pl.Float64},
    )


def _per_thousand_views(results: pl.DataFrame) -> pl.DataFrame:
    return results.with_columns(
        extra_ratings_per_1000_views=pl.col("susd_effect") / pl.col("views") * 1000
    )


def plot_views(results: pl.DataFrame, *, paths: tuple[os.PathLike, ...]) -> None:
    """Top: the views of every review (the ones left out of the summaries as
    rings: the views don't depend on the model) with their rolling median.
    Bottom: the extra ratings per 1,000 views of the reviews in the summaries,
    with their rolling median. The dots as in the main chart, both with the
    eras."""

    sns.set_style("dark")
    reviews = _per_thousand_views(results.drop_nulls("views"))
    summary = reviews.filter("in_summary")
    fig, (ax_views, ax_ratio) = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    first_review = reviews["review_date"].min()
    assert isinstance(first_review, date)

    median_label = f"Median ({VIEWS_WINDOW_MONTHS}-month window)"
    _scatter_reviews(ax_views, reviews, "review_date", "views", left_out=True)
    views_median = rolling_median(reviews, "views")
    ax_views.plot(
        views_median["month"],
        views_median["median"],
        color="black",
        lw=3,
        label=median_label,
    )
    _mark_eras(ax_views, first_review, labels=True)
    ax_views.set_yscale("log")
    ax_views.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _views_label(v)))
    ax_views.yaxis.set_minor_formatter(NullFormatter())
    ax_views.set_ylabel("YouTube views\n(as of December 2026)")
    ax_views.set_title("Reach and influence of SU&SD reviews", pad=32)

    ax_ratio.axhline(0, color="grey", lw=1)
    _scatter_reviews(ax_ratio, summary, "review_date", "extra_ratings_per_1000_views")
    ratio_median = rolling_median(summary, "extra_ratings_per_1000_views")
    ax_ratio.plot(
        ratio_median["month"],
        ratio_median["median"],
        color="black",
        lw=3,
        label=median_label,
    )
    _mark_eras(ax_ratio, first_review, labels=False)
    ax_ratio.set_ylabel("Extra ratings\nper 1,000 views")
    legend = _review_legends(ax_views, sizes_ax=ax_ratio)

    _save(fig, paths, [legend], "views chart")


@dataclass(frozen=True, kw_only=True)
class Factor:
    """A measure the effect is compared to, on a log scale."""

    column: str
    label: str
    ticks: tuple[float, ...]
    # File name of its chart (without the extension) and the chart's title
    name: str
    title: str


FACTORS = (
    Factor(
        column="num_ratings_before_review",
        label="Ratings before the review",
        ticks=(100, 1_000, 10_000),
        name="susd_effect_by_size",
        title="The SU&SD effect by the game's size",
    ),
    Factor(
        column="duration_minutes",
        label="Length of the review (minutes)",
        ticks=(5, 10, 20, 40),
        name="susd_effect_by_length",
        title="The SU&SD effect by the length of the review",
    ),
    Factor(
        column="views",
        label="YouTube views",
        ticks=(100_000, 300_000, 1_000_000),
        name="susd_effect_by_views",
        title="The SU&SD effect by YouTube views",
    ),
)


def plot_factor(
    results: pl.DataFrame,
    factor: Factor,
    *,
    paths: tuple[os.PathLike, ...],
) -> None:
    """The relative effect of the reviews in the summaries against the factor,
    the dots as in the main chart, with Spearman's rank correlation."""

    sns.set_style("dark")
    summary = results.filter("in_summary").with_columns(
        effect_ratio=1 + pl.col("susd_effect_rel")
    )
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.axhline(1, color="grey", lw=1)
    _scatter_reviews(ax, summary, factor.column, "effect_ratio")
    valid = summary.drop_nulls(factor.column)
    rho = spearmanr(valid[factor.column], valid["susd_effect_rel"]).statistic
    ax.set_title(f"{factor.title}\n(Spearman's ρ = {rho:+.2f})")
    ax.set_xscale("log")
    ax.xaxis.set_major_locator(FixedLocator(factor.ticks))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.xaxis.set_major_formatter(
        FuncFormatter(lambda v, _: _views_label(v))
        if factor.column == "views"
        else FuncFormatter(lambda v, _: f"{v:,g}")
    )
    ax.set_xlabel(factor.label)
    _effect_axis(ax)
    legend = _review_legends(ax)

    _save(fig, paths, [legend], f"chart {factor.name}")


@dataclass(frozen=True, kw_only=True)
class Coefficient:
    term: str
    estimate: float
    low: float
    high: float
    p_value: float


def effect_regression(
    results: pl.DataFrame, *, confidence: float = 0.95
) -> tuple[list[Coefficient], int, float]:
    """Least squares of log(1 + relative effect) on log10 of the ratings before
    the review, of the review's length and of its views, and the years since
    the first review, over the reviews in the summaries. Returns the
    coefficients (without the intercept) with their intervals and p-values, the
    number of reviews and R².

    A coefficient b on a log10 term means: ten times as much goes with
    exp(b) times the actual / predicted new ratings, the rest being equal.
    """

    summary = results.filter("in_summary").drop_nulls(
        ["views", "duration_minutes", "num_ratings_before_review"]
    )
    first = summary["review_date"].min()
    assert isinstance(first, date)
    terms = {
        "log10 ratings before the review": np.log10(
            summary["num_ratings_before_review"].to_numpy().astype(float)
        ),
        "log10 length (minutes)": np.log10(summary["duration_minutes"].to_numpy()),
        "log10 views": np.log10(summary["views"].to_numpy().astype(float)),
        "Years since the first review": np.array(
            [(day - first).days / 365.25 for day in summary["review_date"]]
        ),
    }
    y = np.log1p(summary["susd_effect_rel"].to_numpy())
    x = np.column_stack([np.ones(len(y)), *terms.values()])
    coefficients, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    residuals = y - x @ coefficients
    degrees = len(y) - x.shape[1]
    variance = residuals @ residuals / degrees
    errors = np.sqrt(np.diag(variance * np.linalg.inv(x.T @ x)))
    quantile = float(t_dist.ppf(1 - (1 - confidence) / 2, degrees))
    r_squared = 1 - residuals @ residuals / np.sum((y - y.mean()) ** 2)
    return (
        [
            Coefficient(
                term=term,
                estimate=float(estimate),
                low=float(estimate - quantile * error),
                high=float(estimate + quantile * error),
                p_value=float(2 * t_dist.sf(abs(estimate / error), degrees)),
            )
            for term, estimate, error in zip(
                terms, coefficients[1:], errors[1:], strict=True
            )
        ],
        len(y),
        float(r_squared),
    )


def angles_markdown(results: pl.DataFrame) -> str:
    """Rank correlations, the regression and the views per era."""

    summary = _per_thousand_views(results.filter("in_summary"))
    reviews = results.drop_nulls("views")

    def days(frame: pl.DataFrame) -> np.ndarray:
        return frame["review_date"].to_numpy().astype("datetime64[D]").astype(int)

    correlations = [
        (
            "Relative effect",
            label,
            summary.drop_nulls(column),
            lambda frame, column=column: frame[column].to_numpy(),
            lambda frame: frame["susd_effect_rel"].to_numpy(),
        )
        for column, label in ((factor.column, factor.label) for factor in FACTORS)
    ] + [
        (
            "Relative effect",
            "Review date",
            summary,
            days,
            lambda frame: frame["susd_effect_rel"].to_numpy(),
        ),
        (
            "Views (all reviews)",
            "Review date",
            reviews,
            days,
            lambda frame: frame["views"].to_numpy(),
        ),
        (
            "Extra ratings per 1,000 views",
            "Review date",
            summary.drop_nulls("extra_ratings_per_1000_views"),
            days,
            lambda frame: frame["extra_ratings_per_1000_views"].to_numpy(),
        ),
    ]
    correlation_rows = []
    for measure, other, frame, x_values, y_values in correlations:
        result = spearmanr(x_values(frame), y_values(frame))
        correlation_rows.append(
            [
                measure,
                other,
                str(len(frame)),
                f"**{result.statistic:+.2f}**",
                f"{result.pvalue:.3f}",
            ]
        )
    correlation_table = _markdown(
        ["Measure", "Against", "Reviews", "Spearman's ρ", "p"],
        [":---", ":---", "---:", "---:", "---:"],
        correlation_rows,
    )

    coefficients, num_reviews, r_squared = effect_regression(results)
    regression_table = _markdown(
        ["Term", "Coefficient", "95% interval", "p"],
        [":---", "---:", ":---:", "---:"],
        [
            [
                coefficient.term,
                f"**{coefficient.estimate:+.3f}**",
                f"{coefficient.low:+.3f} to {coefficient.high:+.3f}",
                f"{coefficient.p_value:.3f}",
            ]
            for coefficient in coefficients
        ],
    )

    preliminary = {era.name for era in ERAS if era.preliminary}
    era_rows = []
    for name, era_reviews, era_summary in (
        *(
            (
                era.name,
                reviews.filter(pl.col("era") == era.name),
                summary.filter(pl.col("era") == era.name),
            )
            for era in ERAS
        ),
        ("All", reviews, summary),
    ):
        if len(era_reviews) < (MIN_ERA_REVIEWS if name != "All" else 1):
            continue
        ratio = era_summary["extra_ratings_per_1000_views"].drop_nulls()
        era_rows.append(
            [
                name + (" *(preliminary)*" if name in preliminary else ""),
                str(len(era_reviews)),
                _views_label(float(np.median(era_reviews["views"].to_numpy()))),
                str(len(era_summary)),
                f"{float(np.median(ratio.to_numpy())):+.2f}" if len(ratio) else "–",
            ]
        )
    era_table_md = _markdown(
        [
            "Era",
            "Reviews",
            "Median views",
            "In the summaries",
            "Median extra ratings per 1,000 views",
        ],
        [":---", "---:", "---:", "---:", "---:"],
        era_rows,
    )

    return (
        "## Rank correlations\n\n"
        f"{correlation_table}\n\n"
        "The relative effect, the length and the extra ratings per 1,000 views "
        "are for the reviews in the summaries, the views over time for all "
        "reviews. The views are those as of December 2026: older videos had "
        "longer to collect them.\n\n"
        "## Regression\n\n"
        f"log(1 + relative effect) on these terms, least squares over "
        f"{num_reviews} reviews in the summaries, R² = {r_squared:.2f}:\n\n"
        f"{regression_table}\n\n"
        "For a log10 term, ten times as much goes with exp(coefficient) times "
        "the actual / predicted new ratings, the other terms being equal.\n\n"
        "## Views per era\n\n"
        f"{era_table_md}\n\n"
        f"Eras with fewer than {MIN_ERA_REVIEWS} reviews have no row."
    )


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
                "exclusion": new_review.get("exclusion"),
                "placebo_p_value": new_review.get("placebo_p_value"),
                "placebo_p_value_lower": new_review.get("placebo_p_value_lower"),
            }
        )
    return pl.DataFrame(
        rows,
        schema_overrides={
            "review_date": pl.Date,
            "susd_effect_rel": pl.Float64,
            "in_summary": pl.Boolean,
            "exclusion": pl.String,
            "placebo_p_value": pl.Float64,
            "placebo_p_value_lower": pl.Float64,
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


def era_markdown(
    eras: pl.DataFrame,
    permutation_p_value: float,
    *,
    small_eras: dict[str, int] | None = None,
) -> str:
    """The era table; small_eras are the eras without a row, with their number
    of reviews in the summaries."""

    preliminary = {era.name for era in ERAS if era.preliminary}
    small = "".join(
        f"{name}{' *(preliminary)*' if name in preliminary else ''}: "
        f"{count} review{'' if count == 1 else 's'}, too few for a row of its own "
        "(counted in All).\n\n"
        for name, count in (small_eras or {}).items()
    )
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
            _percent(row["share_above_placebos"], sign=False),
            _percent(row["share_below_placebos"], sign=False),
            _percent(row["share_either"], sign=False),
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
            "Any increase",
            "Significantly more ratings",
            "Significantly fewer ratings",
            "Either",
        ],
        [":---", "---:", "---:", ":---:", "---:", "---:", "---:", "---:", "---:"],
        rows,
    )
    return (
        f"{table}\n\n"
        f"{small}"
        "Significantly more (fewer) ratings: the effect is larger (smaller) than "
        f"nearly all placebo effects, p < {SIGNIFICANCE_LEVEL} "
        f"(by chance alone: {SIGNIFICANCE_LEVEL:.0%} each).\n\n"
        f"Permutation test on the era labels: p = {permutation_p_value:.3f}"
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
            + ("" if row["in_summary"] in (True, None) else f" ({row['exclusion']})"),
            _p_value(row["placebo_p_value"]),
            _p_value(row["placebo_p_value_lower"]),
        ]
        for row in comparison.iter_rows(named=True)
    ]
    return _markdown(
        [
            "Game",
            "2024 date",
            "2024 effect",
            "Review",
            "New effect",
            "Placebo p (larger)",
            "Placebo p (smaller)",
        ],
        [":---", ":---:", "---:", ":---:", "---:", "---:", "---:"],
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
    "views",
    "duration_minutes",
    "fit_error",
    "fit_error_ratings",
    "growth_ratio",
    "count_gap",
    "count_gap_ratings",
    "effective_controls",
    "exclusion",
    "placebo_games",
    "placebo_larger_effect",
    "placebo_p_value",
    "placebo_p_value_lower",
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
        "--videos-file",
        type=Path,
        default=Path("videos/shutupandsitdown.csv"),
        help="Video table with the views and lengths of the videos "
        "(default: videos/shutupandsitdown.csv)",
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
    results = results.join(load_views(args.videos_file), on="video_id", how="left")
    LOGGER.info(
        "Views for %d reviews from <%s>",
        results["views"].is_not_null().sum(),
        args.videos_file,
    )

    csv_path = output_dir / "susd_effect.csv"
    results.select(CSV_COLUMNS).write_csv(csv_path)
    LOGGER.info("Saved the results to <%s>", csv_path)

    (output_dir / "reviews.md").write_text(result_table(results) + "\n")

    rolling = rolling_significance(results)
    plot_trend(
        results,
        rolling,
        paths=(
            output_dir / "susd_effect_trend.svg",
            output_dir / "susd_effect_trend.png",
        ),
    )

    plot_views(
        results,
        paths=(output_dir / "susd_views.svg", output_dir / "susd_views.png"),
    )
    for factor in FACTORS:
        plot_factor(
            results,
            factor,
            paths=(
                output_dir / f"{factor.name}.svg",
                output_dir / f"{factor.name}.png",
            ),
        )
    # Interactive versions of the same charts; imported here as the module
    # builds on this one
    from synthetic_control.interactive import write_charts

    write_charts(results, rolling, output_dir)
    (output_dir / "angles.md").write_text(angles_markdown(results) + "\n")

    summary = results.filter("in_summary")
    era_counts = dict(summary["era"].value_counts().iter_rows())
    small_eras = {
        era.name: era_counts[era.name]
        for era in ERAS
        if 0 < era_counts.get(era.name, 0) < MIN_ERA_REVIEWS
    }
    tested = summary.filter(~pl.col("era").is_in(list(small_eras)))
    permutation_p_value = era_permutation_test(
        tested["susd_effect_rel"].to_numpy(),
        tested["era"].to_numpy(),
        rng=rng,
    )
    eras = era_table(results, rng=rng)
    (output_dir / "eras.md").write_text(
        era_markdown(eras, permutation_p_value, small_eras=small_eras) + "\n"
    )

    top = top_effects(results, min_new_ratings=args.min_new_ratings)
    (output_dir / "top_effects.md").write_text(top_effects_markdown(top) + "\n")

    comparison = compare_2023(results, args.old_results)
    (output_dir / "reviews_2023.md").write_text(
        compare_2023_markdown(comparison) + "\n"
    )

    LOGGER.info("Saved the tables to <%s>", output_dir)


if __name__ == "__main__":
    _main()
