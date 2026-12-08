import logging
import math
import os
import textwrap
from collections.abc import Collection
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import seaborn as sns
from matplotlib import dates as mdates
from matplotlib import pyplot as plt
from matplotlib.axes import Axes

from synthetic_control.data import irregular_games, window_counts
from synthetic_control.models import (
    FitChecks,
    FitMeasures,
    PlaceboResult,
    placebo_test,
    sample_control_group,
    train_test_split,
    weights_and_predictions,
)
from synthetic_control.reviews import GameData, GameResult

sns.set_style("dark")

LOGGER = logging.getLogger(__name__)


def plot_ratings(
    data: pl.DataFrame,
    game: GameData,
    y_pred: np.ndarray | None = None,
    *,
    y_label: str = "Num Ratings",
    ax: Axes | None = None,
) -> Axes:
    if ax is None:
        _, ax = plt.subplots()

    sns.lineplot(
        x=data["timestamp"],
        y=data[str(game.bgg_id)],
        label=game.name,
        color="purple",
        lw=3,
        ax=ax,
    )

    if y_pred is not None:
        sns.lineplot(
            x=data["timestamp"],
            y=y_pred,
            label="Synthetic Control",
            color="crimson",
            lw=3,
            ax=ax,
        )
        y_pred_min = y_pred.min()
        y_pred_max = y_pred.max()

    else:
        y_pred_min = math.inf
        y_pred_max = -math.inf

    values = data[str(game.bgg_id)].to_numpy()
    ax.vlines(
        x=mdates.date2num(game.date_review),
        ymin=min(values.min(), y_pred_min),
        ymax=max(values.max(), y_pred_max),
        label="SU&SD video",
        linestyle=":",
        color="purple",
        lw=2,
    )

    ax.tick_params(axis="x", labelrotation=45)
    ax.set_xlabel("")
    ax.set_ylabel(y_label)
    ax.set_title(_title(game))
    ax.legend()

    return ax


def _title(game: GameData) -> str:
    """The game's name (wrapped if long) and the review date."""

    review_day = (
        game.date_review.date()
        if isinstance(game.date_review, datetime)
        else game.date_review
    )
    return f"{textwrap.fill(game.name, 50)}\nSU&SD review on {review_day.isoformat()}"


def plot_effect(
    data: pl.DataFrame,
    game: GameData,
    y_pred: np.ndarray,
    *,
    y_label: str = "Additional Ratings",
    ax: Axes | None = None,
) -> Axes:
    if ax is None:
        _, ax = plt.subplots()

    effect = data[str(game.bgg_id)] - y_pred

    timestamps = mdates.date2num(data["timestamp"].to_numpy())
    ax.hlines(
        y=0,
        xmin=timestamps.min(),
        xmax=timestamps.max(),
        color="purple",
        lw=2,
    )

    sns.lineplot(
        x=data["timestamp"],
        y=effect,
        label="SU&SD effect",
        color="crimson",
        lw=3,
        ax=ax,
    )

    plt.vlines(
        x=mdates.date2num(game.date_review),
        ymin=effect.to_numpy().min(),
        ymax=effect.to_numpy().max(),
        label="SU&SD video",
        linestyle=":",
        color="purple",
        lw=2,
    )

    ax.tick_params(axis="x", labelrotation=45)

    ax.set_xlabel("")
    ax.set_ylabel(y_label)
    ax.set_title(_title(game))
    ax.legend()

    return ax


def plot_placebo(
    data: pl.DataFrame,
    game: GameData,
    y_pred: np.ndarray,
    placebo_results: list[PlaceboResult],
    *,
    y_label: str = "Additional Ratings",
    ax: Axes | None = None,
) -> Axes:
    """Plot the placebo effects as faint lines behind the actual effect."""

    if ax is None:
        _, ax = plt.subplots()

    for i, placebo_result in enumerate(placebo_results):
        sns.lineplot(
            x=data["timestamp"],
            y=placebo_result.effect,
            # One legend entry for all placebo games
            label="Placebo games" if i == 0 else None,
            color="pink",
            lw=2,
            alpha=0.4,
            ax=ax,
        )

    return plot_effect(data, game, y_pred, y_label=y_label, ax=ax)


def process_game(
    rating_data: pl.LazyFrame,
    game: GameData,
    *,
    values: str = "num_ratings",
    plot_dir: os.PathLike | None = None,
    exclude_ids: Collection[int] = (),
    match_trend: bool = True,
    min_effective_controls: float = 1.0,
    checks: FitChecks | None = None,
    placebo_games: int = 0,
    y_label: str = "Num Ratings",
    rng: np.random.Generator | None = None,
) -> GameResult | None:
    """Fit the synthetic control for one review.

    rating_data has one row per game and day with the count in the values column,
    as returned by data.load_counts(). Control games come from the other games,
    except those in exclude_ids (e.g. other reviewed games) and those whose count
    jumps or drops in the window (see data.irregular_games); the same goes for
    the placebo games and their control games. See
    models.sample_control_group for match_trend and models.train_weights_slsqp
    for min_effective_controls. Returns None if the game has no count before the
    review, didn't grow before the review or there are no control games.

    The result flags reviews whose fit can't measure an effect, all from the
    time before the review, see models.FitMeasures.flags for the flags and
    checks for their thresholds (default: FitChecks()). The placebo test (placebo_games > 0) only
    counts placebo games without any of these flags.
    """

    checks = FitChecks() if checks is None else checks
    rng = np.random.default_rng() if rng is None else rng
    LOGGER.info("Processing game %s", game)

    review_day = (
        game.date_review.date()
        if isinstance(game.date_review, datetime)
        else game.date_review
    )
    window = window_counts(
        rating_data,
        start=review_day - timedelta(days=game.days_before),
        end=review_day + timedelta(days=game.days_after),
        values=values,
    )
    if str(game.bgg_id) not in window.columns:
        LOGGER.warning("No counts for %s, skipping", game)
        return None
    data = window.filter(pl.col(str(game.bgg_id)).is_not_null())
    if data.filter(pl.col("timestamp") < game.date_review).is_empty():
        LOGGER.warning("No counts before the review for %s, skipping", game)
        return None

    irregular_ids = irregular_games(data)
    LOGGER.info(
        "%s: %d games with irregular counts in the window aren't control games",
        game.name,
        len(irregular_ids),
    )
    exclude_ids = {*exclude_ids, *irregular_ids}

    data_train, data_test = train_test_split(
        data=data,
        game=game,
    )

    control_ids = sample_control_group(
        data=data_train,
        game=game,
        exclude_ids=exclude_ids,
        match_trend=match_trend,
        rng=rng,
    )
    if len(control_ids) == 0:
        LOGGER.warning(
            "No growth before the review or no control games for %s, skipping",
            game,
        )
        return None

    X_train = data_train.select(*control_ids).to_numpy()
    y_train = data_train.select(str(game.bgg_id)).to_numpy().reshape(-1)
    X_test = data_test.select(*control_ids).to_numpy()
    y_test = data_test.select(str(game.bgg_id)).to_numpy().reshape(-1)

    weights, y_pred_train, y_pred_test = weights_and_predictions(
        X_train=X_train,
        y_train=y_train,
        X_test=X_test,
        min_effective_controls=min_effective_controls,
    )
    measures = FitMeasures.of(y_train, y_pred_train, weights)
    flags = measures.flags(checks)
    if any(flags.values()):
        LOGGER.warning(
            "Flags for %s: %s (%s)",
            game.name,
            ", ".join(flag for flag, is_set in flags.items() if is_set),
            measures,
        )

    y_pred = np.concatenate((y_pred_train, y_pred_test))

    important_weights = sorted(
        sorted(zip(weights, control_ids), key=lambda x: -abs(x[0]))[:10],
        reverse=True,
    )
    model = {
        bgg_id: weight for weight, bgg_id in important_weights if abs(weight) >= 0.001
    }
    model_str = "\n+ ".join(
        f"{weight:.3} * <{bgg_id}>" for bgg_id, weight in model.items()
    )

    ratings_train = y_train[-1]
    ratings_test = y_test[-1]
    susd_effect = ratings_test - y_pred[-1]
    new_ratings = ratings_test - ratings_train
    new_ratings_predicted = y_pred[-1] - ratings_train
    # Relative to the predicted new ratings, which the review can't affect: from
    # -100% (no new ratings at all) upwards, +100% means twice the prediction
    susd_effect_rel = (
        float(susd_effect / new_ratings_predicted)
        if new_ratings_predicted > 0
        else None
    )

    placebo_results = []
    placebo_larger_effect = None
    if placebo_games > 0:
        all_placebo_results = placebo_test(
            game=game,
            data_train=data_train,
            data_test=data_test,
            control_ids=control_ids,
            num_games=placebo_games,
            checks=checks,
            exclude_ids=exclude_ids,
            match_trend=match_trend,
            min_effective_controls=min_effective_controls,
            rng=rng,
        )
        placebo_results = [
            placebo_result
            for placebo_result in all_placebo_results
            if not placebo_result.flags
        ]
        placebo_larger_effect = sum(
            placebo_result.effect[-1] >= susd_effect
            for placebo_result in placebo_results
        )
        LOGGER.info(
            "%s: %d out of %d placebo games have a larger effect "
            "(%d ignored for flags)",
            game.name,
            placebo_larger_effect,
            len(placebo_results),
            len(all_placebo_results) - len(placebo_results),
        )

    plot_path_placebo = None
    if plot_dir is None:
        plot_path_ratings = None
        plot_path_synthetic_control = None
        plot_path_effect = None
    else:
        plot_dir = Path(plot_dir).resolve()

        plot_path_ratings = plot_dir / f"{game.key}_ratings.svg"
        plot_ratings(data, game, y_label=y_label)
        plt.tight_layout()
        plt.savefig(plot_path_ratings)
        plt.close()

        plot_path_synthetic_control = plot_dir / f"{game.key}_synthetic_control.svg"
        plot_ratings(data, game, y_pred, y_label=y_label)
        plt.tight_layout()
        plt.savefig(plot_path_synthetic_control)
        plt.close()

        plot_path_effect = plot_dir / f"{game.key}_susd_effect.svg"
        plot_effect(data, game, y_pred)
        plt.tight_layout()
        plt.savefig(plot_path_effect)
        plt.close()

        if placebo_games > 0:
            plot_path_placebo = plot_dir / f"{game.key}_susd_effect_placebo.svg"
            plot_placebo(data, game, y_pred, placebo_results)
            plt.tight_layout()
            plt.savefig(plot_path_placebo)
            plt.close()

    return GameResult(
        game_data=game,
        num_ratings_before_review=ratings_train,
        new_ratings=int(new_ratings),
        new_ratings_predicted=int(new_ratings_predicted),
        susd_effect=int(susd_effect),
        susd_effect_rel=susd_effect_rel,
        fit_error=measures.fit_error,
        fit_error_ratings=measures.fit_error_ratings,
        effective_controls=measures.effective_controls,
        history_days=measures.history_days,
        growth_ratio=measures.growth_ratio,
        count_gap=measures.count_gap,
        count_gap_ratings=measures.count_gap_ratings,
        **flags,
        model=model,
        model_str=model_str,
        plot_path_ratings=plot_path_ratings,
        plot_path_synthetic_control=plot_path_synthetic_control,
        placebo_games=len(placebo_results) if placebo_games > 0 else None,
        placebo_larger_effect=placebo_larger_effect,
        plot_path_effect=plot_path_effect,
        plot_path_placebo=plot_path_placebo,
    )
