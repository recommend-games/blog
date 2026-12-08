from collections.abc import Collection
from dataclasses import dataclass, replace

import numpy as np
import polars as pl
from scipy.optimize import fmin_slsqp

from synthetic_control.reviews import GameData

# Largest difference in the share of the increase in the second half of the
# training data between a game and its control games, with match_trend
TREND_TOLERANCE = 0.1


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
    match_trend: bool = True,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Sample control games that grew about as much as the game before the review.

    Candidates have a count on every day of the training data, aren't in
    exclude_ids, and gained more than zero, but less than twice as many ratings
    as the game over the training data. The closer a candidate's increase is to
    the game's, the more likely it's drawn.

    With match_trend, candidates also need a similar trend: the share of their
    increase that falls into the second half of the training data (0.5 for
    steady growth, less for slowing growth) differs by less than TREND_TOLERANCE
    from the game's, and the closer it is, the more likely they're drawn.

    Returns an empty array if the game didn't grow or there are no candidates.
    """

    rng = np.random.default_rng() if rng is None else rng

    excluded = {"train_test", "timestamp", str(game.bgg_id), *map(str, exclude_ids)}
    counts = data.select(column for column in data.columns if column not in excluded)

    game_counts = data[str(game.bgg_id)]
    target = game_counts[-1] - game_counts[0]
    if not target > 0:
        return np.array([], dtype=str)

    complete = counts.null_count().to_numpy()[0] == 0
    # Nulls turn into NaN, but those columns aren't complete anyway
    first = counts[0].to_numpy()[0]
    last = counts[-1].to_numpy()[0]
    increase = last - first
    is_candidate = complete & (increase > 0) & (increase < 2 * target)
    weights = 1 - np.abs(1 - increase / target)

    if match_trend:
        middle = len(data) // 2
        game_share = (game_counts[-1] - game_counts[middle]) / target
        # Games without an increase get NaN or infinite weights, but they aren't
        # candidates anyway
        with np.errstate(divide="ignore", invalid="ignore"):
            share = (last - counts[middle].to_numpy()[0]) / increase
            trend_weights = 1 - np.abs(share - game_share) / TREND_TOLERANCE
            weights = weights * trend_weights
        is_candidate &= trend_weights > 0

    if not is_candidate.any():
        return np.array([], dtype=str)

    candidates = np.array(counts.columns)[is_candidate]
    weights = weights[is_candidate]
    return rng.choice(
        a=candidates,
        size=min(game.max_control_games, len(candidates)),
        replace=False,
        p=weights / weights.sum(),
    )


def train_weights_slsqp(
    X_train: np.ndarray,
    y_train: np.ndarray,
    *,
    min_effective_controls: float = 1.0,
) -> np.ndarray:
    """Convex combination of the columns of X_train that best fits y_train.

    min_effective_controls spreads the weights: the effective number of control
    games, 1 / sum(weights**2), has to be at least this (1 means no constraint,
    equal weights on k games give k).
    """

    def loss(weights):
        return np.sqrt(np.mean((y_train - X_train.dot(weights)) ** 2))

    num_controls = X_train.shape[1]
    weights_init = np.ones(num_controls) / num_controls
    max_concentration = 1 / min(min_effective_controls, num_controls)

    return fmin_slsqp(
        func=loss,
        x0=weights_init,
        f_eqcons=lambda weights: np.array([np.sum(weights) - 1]),
        f_ieqcons=lambda weights: np.array([max_concentration - np.sum(weights**2)]),
        bounds=[(0.0, 1.0)] * num_controls,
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
    *,
    min_effective_controls: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fit the synthetic control to the game's new ratings per day before the review.

    The weights are a convex combination (SLSQP) of the control games' daily
    rates (see daily_rates), so the synthetic game has to match the game's trend
    up to the review, not just its total increase. The predictions are counts
    again, anchored at the game's last count before the review: the synthetic
    count on each day is that count plus the weighted change of the control
    games' counts since then. See train_weights_slsqp for min_effective_controls.
    """

    weights = train_weights_slsqp(
        daily_rates(X_train),
        daily_rates(y_train),
        min_effective_controls=min_effective_controls,
    )
    X_last = X_train[-1]
    y_last = y_train[-1]
    return (
        weights,
        y_last + (X_train - X_last).dot(weights),
        y_last + (X_test - X_last).dot(weights),
    )


def fit_error_ratings(y_train: np.ndarray, y_pred_train: np.ndarray) -> float:
    """RMSE of the daily rates before the review, in ratings per day."""

    rates = daily_rates(y_train)
    return float(np.sqrt(np.mean((rates - daily_rates(y_pred_train)) ** 2)))


def fit_error(y_train: np.ndarray, y_pred_train: np.ndarray) -> float:
    """RMSE of the daily rates before the review, relative to the game's mean rate."""

    return fit_error_ratings(y_train, y_pred_train) / float(daily_rates(y_train).mean())


@dataclass(frozen=True, kw_only=True)
class FitChecks:
    """Thresholds for the flags of a fit, see FitMeasures.flags."""

    max_fit_error: float = 0.7
    min_fit_error: float = 0.5
    min_history_days: int = 25
    max_count_gap: float = 0.03
    min_count_gap: float = 10.0
    few_controls_below: float = 1.25


@dataclass(frozen=True, kw_only=True)
class FitMeasures:
    """How well the synthetic game follows the game before the review."""

    # RMSE of the daily rates relative to the game's mean rate and in ratings
    # per day, see fit_error and fit_error_ratings
    fit_error: float
    fit_error_ratings: float
    # Days with a count before the review
    history_days: int
    # Count at the review relative to the first count in the window
    growth_ratio: float
    # RMSE of the gap between the game's and the synthetic count, in ratings
    # and relative to the game's increase
    count_gap_ratings: float
    count_gap: float
    # 1 / sum(weights**2): equal weights on k games give k
    effective_controls: float

    @classmethod
    def of(
        cls,
        y_train: np.ndarray,
        y_pred_train: np.ndarray,
        weights: np.ndarray,
    ) -> FitMeasures:
        """The game must have grown before the review (as control games have to)."""

        count_gap_ratings = float(np.sqrt(np.mean((y_train - y_pred_train) ** 2)))
        return cls(
            fit_error=fit_error(y_train, y_pred_train),
            fit_error_ratings=fit_error_ratings(y_train, y_pred_train),
            history_days=len(y_train),
            growth_ratio=float(y_train[-1] / max(y_train[0], 1)),
            count_gap_ratings=count_gap_ratings,
            count_gap=float(count_gap_ratings / (y_train[-1] - y_train[0])),
            effective_controls=float(1 / np.sum(weights**2)),
        )

    def flags(self, checks: FitChecks) -> dict[str, bool]:
        """Whether the fit can't measure an effect, by reason:

        * poor_fit: the fit error is above max_fit_error and the RMSE of the
          daily rates above min_fit_error ratings per day (for games with few
          ratings per day, the fit error is mostly single ratings arriving a day
          earlier or later, which no synthetic game can or should follow);
        * short_history: fewer than min_history_days days with a count;
        * poor_count_fit: the count gap is more than max_count_gap times the
          game's increase and more than min_count_gap ratings, i.e. the synthetic
          game visibly drifts away from the game in the plots (for games with
          few ratings, a gap of a few ratings is a large share of their
          increase, but invisible);
        * few_controls: fewer than few_controls_below effective control games.
        """

        return {
            "poor_fit": (
                self.fit_error > checks.max_fit_error
                and self.fit_error_ratings > checks.min_fit_error
            ),
            "short_history": self.history_days < checks.min_history_days,
            "poor_count_fit": (
                self.count_gap > checks.max_count_gap
                and self.count_gap_ratings > checks.min_count_gap
            ),
            "few_controls": self.effective_controls < checks.few_controls_below,
        }


def sample_control_and_predict(
    game: GameData,
    data_train: pl.DataFrame,
    data_test: pl.DataFrame,
    *,
    exclude_ids: Collection[int] = (),
    match_trend: bool = True,
    min_effective_controls: float = 1.0,
    rng: np.random.Generator | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Weights and predictions before and after the review (see
    weights_and_predictions), None without control games."""

    rng = np.random.default_rng() if rng is None else rng

    control_ids = sample_control_group(
        data=data_train,
        game=game,
        exclude_ids=exclude_ids,
        match_trend=match_trend,
        rng=rng,
    )
    if len(control_ids) == 0:
        return None

    X_train = data_train.select(*control_ids).to_numpy()
    y_train = data_train[str(game.bgg_id)].to_numpy()
    X_test = data_test.select(*control_ids).to_numpy()

    return weights_and_predictions(
        X_train,
        y_train,
        X_test,
        min_effective_controls=min_effective_controls,
    )


@dataclass(frozen=True, kw_only=True)
class PlaceboResult:
    bgg_id: str
    effect: np.ndarray
    measures: FitMeasures
    # Flags that are set, see FitMeasures.flags; empty if the placebo game counts
    flags: tuple[str, ...]


def placebo_test(
    game: GameData,
    data_train: pl.DataFrame,
    data_test: pl.DataFrame,
    control_ids: np.ndarray,
    *,
    num_games: int = 128,
    checks: FitChecks | None = None,
    exclude_ids: Collection[int] = (),
    match_trend: bool = True,
    min_effective_controls: float = 1.0,
    rng: np.random.Generator | None = None,
) -> list[PlaceboResult]:
    """Placebo test: pretend games from the control group got the treatment.

    Fits the same synthetic control for games from the treated game's control
    group, in random order, as if each of them had been reviewed on the same day.
    If the treated game's effect is large compared to these placebo effects, it
    is unlikely to be down to chance. See Abadie, Diamond & Hainmueller (2010),
    https://doi.org/10.1198/jasa.2009.ap08746, and the "Making Inference"
    section of https://matheusfacure.github.io/python-causality-handbook/15-Synthetic-Control.html
    (which calls it "Fisher's Exact Test").

    A placebo game only counts if the fit could measure an effect, i.e. it has
    none of the flags a review would get with checks (see FitMeasures.flags;
    every placebo game counts if None). Stops once num_games placebo games count
    or the control group is used up. Returns every fitted placebo game,
    including those with flags.
    """

    rng = np.random.default_rng() if rng is None else rng

    results: list[PlaceboResult] = []
    counted = 0
    for bgg_id in rng.permutation(control_ids):
        if counted >= num_games:
            break
        placebo_game = replace(game, bgg_id=int(bgg_id), name=str(bgg_id))
        predictions = sample_control_and_predict(
            placebo_game,
            data_train,
            data_test,
            exclude_ids=exclude_ids,
            match_trend=match_trend,
            min_effective_controls=min_effective_controls,
            rng=rng,
        )
        if predictions is None:
            continue
        weights, y_pred_train, y_pred_test = predictions
        y_train = data_train[str(bgg_id)].to_numpy()
        y_test = data_test[str(bgg_id)].to_numpy()
        effect = np.concatenate((y_train - y_pred_train, y_test - y_pred_test))
        measures = FitMeasures.of(y_train, y_pred_train, weights)
        flags = (
            ()
            if checks is None
            else tuple(
                flag for flag, is_set in measures.flags(checks).items() if is_set
            )
        )
        results.append(
            PlaceboResult(
                bgg_id=str(bgg_id),
                effect=effect,
                measures=measures,
                flags=flags,
            )
        )
        if not flags:
            counted += 1

    return results
