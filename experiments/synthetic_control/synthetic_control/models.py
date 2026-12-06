from collections.abc import Collection
from dataclasses import dataclass, replace

import numpy as np
import polars as pl
from scipy.optimize import fmin_slsqp

from synthetic_control.reviews import GameData


def train_test_split(
    data: pl.DataFrame,
    game: GameData,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    data_train_test = data.with_columns(
        pl.when(pl.col("timestamp") < game.date_review)
        .then(pl.lit("train"))
        .otherwise(pl.lit("test"))
        .alias("train_test")
    ).partition_by("train_test", as_dict=True)

    return (
        data_train_test[("train",)].sort("timestamp"),
        data_train_test[("test",)].sort("timestamp"),
    )


def sample_control_group(
    data: pl.DataFrame,
    game: GameData,
    *,
    exclude_ids: Collection[int] = (),
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Sample control games that grew about as much as the game before the review.

    Candidates have a count on every day of the training data, aren't in
    exclude_ids, and gained more than zero, but less than twice as many ratings
    as the game over the training data. The closer a candidate's increase is to
    the game's, the more likely it's drawn. Returns an empty array if the game
    didn't grow or there are no candidates.
    """

    rng = np.random.default_rng() if rng is None else rng

    excluded = {"train_test", "timestamp", str(game.bgg_id), *map(str, exclude_ids)}
    counts = data.select(column for column in data.columns if column not in excluded)

    target = data[str(game.bgg_id)][-1] - data[str(game.bgg_id)][0]
    if not target > 0:
        return np.array([], dtype=str)

    complete = counts.null_count().to_numpy()[0] == 0
    # Nulls turn into NaN, but those columns aren't complete anyway
    increase = counts[-1].to_numpy()[0] - counts[0].to_numpy()[0]
    is_candidate = complete & (increase > 0) & (increase < 2 * target)
    if not is_candidate.any():
        return np.array([], dtype=str)

    candidates = np.array(counts.columns)[is_candidate]
    weights = 1 - np.abs(1 - increase[is_candidate] / target)
    return rng.choice(
        a=candidates,
        size=min(game.max_control_games, len(candidates)),
        replace=False,
        p=weights / weights.sum(),
    )


def train_weights_slsqp(X_train: np.ndarray, y_train: np.ndarray) -> np.ndarray:
    def loss(weights):
        return np.sqrt(np.mean((y_train - X_train.dot(weights)) ** 2))

    weights_init = np.ones(X_train.shape[1]) / X_train.shape[1]

    return fmin_slsqp(
        func=loss,
        x0=weights_init,
        f_eqcons=lambda weights: np.sum(weights) - 1,
        bounds=[(0.0, 1.0)] * len(weights_init),
        disp=False,
    )


SMOOTHING_DAYS = 7


def daily_rates(counts: np.ndarray, *, days: int = SMOOTHING_DAYS) -> np.ndarray:
    """New counts per day, averaged over the last days (fewer at the start).

    counts has one row per day. The result has one row less: the rate on each
    day but the first.
    """

    end = np.arange(1, len(counts))
    start = np.maximum(end - days, 0)
    num_days = (end - start).reshape(-1, *([1] * (counts.ndim - 1)))
    return (counts[end] - counts[start]) / num_days


def weights_and_predictions(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fit the synthetic control to the game's new ratings per day before the review.

    The weights are a convex combination (SLSQP) of the control games' daily
    rates (see daily_rates), so the synthetic game has to match the game's trend
    up to the review, not just its total increase. The predictions are counts
    again, anchored at the game's last count before the review: the synthetic
    count on each day is that count plus the weighted change of the control
    games' counts since then.
    """

    weights = train_weights_slsqp(daily_rates(X_train), daily_rates(y_train))
    X_last = X_train[-1]
    y_last = y_train[-1]
    return (
        weights,
        y_last + (X_train - X_last).dot(weights),
        y_last + (X_test - X_last).dot(weights),
    )


def fit_error(y_train: np.ndarray, y_pred_train: np.ndarray) -> float:
    """RMSE of the daily rates before the review, relative to the game's mean rate."""

    rates = daily_rates(y_train)
    rmse = np.sqrt(np.mean((rates - daily_rates(y_pred_train)) ** 2))
    return float(rmse / rates.mean())


def sample_control_and_predict(
    game: GameData,
    data_train: pl.DataFrame,
    data_test: pl.DataFrame,
    *,
    exclude_ids: Collection[int] = (),
    rng: np.random.Generator | None = None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Predictions before and after the review, None without control games."""

    rng = np.random.default_rng() if rng is None else rng

    control_ids = sample_control_group(
        data=data_train,
        game=game,
        exclude_ids=exclude_ids,
        rng=rng,
    )
    if len(control_ids) == 0:
        return None

    X_train = data_train.select(*control_ids).to_numpy()
    y_train = data_train[str(game.bgg_id)].to_numpy()
    X_test = data_test.select(*control_ids).to_numpy()

    _, y_pred_train, y_pred_test = weights_and_predictions(X_train, y_train, X_test)

    return y_pred_train, y_pred_test


@dataclass(frozen=True, kw_only=True)
class PlaceboResult:
    bgg_id: str
    effect: np.ndarray
    train_error: float


def placebo_test(
    game: GameData,
    data_train: pl.DataFrame,
    data_test: pl.DataFrame,
    control_ids: np.ndarray,
    *,
    num_games: int = 128,
    exclude_ids: Collection[int] = (),
    rng: np.random.Generator | None = None,
) -> list[PlaceboResult]:
    """Placebo test: pretend games from the control group got the treatment.

    Fits the same synthetic control for a random sample of the treated game's
    control group, as if each of them had been reviewed on the same day. If the
    treated game's effect is large compared to these placebo effects, it is
    unlikely to be down to chance. See Abadie, Diamond & Hainmueller (2010),
    https://doi.org/10.1198/jasa.2009.ap08746, and the "Making Inference"
    section of https://matheusfacure.github.io/python-causality-handbook/15-Synthetic-Control.html
    (which calls it "Fisher's Exact Test").
    """

    rng = np.random.default_rng() if rng is None else rng

    placebo_ids = rng.choice(
        control_ids,
        min(num_games, len(control_ids)),
        replace=False,
    )

    results = []
    for bgg_id in placebo_ids:
        placebo_game = replace(game, bgg_id=int(bgg_id), name=str(bgg_id))
        predictions = sample_control_and_predict(
            placebo_game,
            data_train,
            data_test,
            exclude_ids=exclude_ids,
            rng=rng,
        )
        if predictions is None:
            continue
        y_pred_train, y_pred_test = predictions
        y_train = data_train[str(bgg_id)].to_numpy()
        y_test = data_test[str(bgg_id)].to_numpy()
        results.append(
            PlaceboResult(
                bgg_id=str(bgg_id),
                effect=np.concatenate((y_train - y_pred_train, y_test - y_pred_test)),
                train_error=fit_error(y_train, y_pred_train),
            )
        )

    return results
