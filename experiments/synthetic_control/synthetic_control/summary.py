import json
from pathlib import Path

import numpy as np

DEFAULT_RESAMPLES = 10_000
DEFAULT_SEED = 11


def median_effect(
    results_path: str | Path,
    *,
    resamples: int = DEFAULT_RESAMPLES,
    confidence: float = 0.95,
    seed: int = DEFAULT_SEED,
) -> tuple[int, float, float, float]:
    """Median relative effect of the reviews without flags, with a bootstrap interval.

    Resamples the reviews with replacement and takes the median of each sample;
    the interval holds the middle confidence share of these medians. Returns the
    number of reviews, the median and the interval's bounds.
    """

    with Path(results_path).open("r") as file:
        results = json.load(file)

    effects = np.array(
        [
            result["susd_effect_rel"]
            for result in results
            if not result["poor_fit"] and not result["short_history"]
        ]
    )
    rng = np.random.default_rng(seed)
    samples = rng.choice(effects, size=(resamples, len(effects)), replace=True)
    medians = np.median(samples, axis=1)
    tail = (1 - confidence) / 2
    low, high = np.quantile(medians, [tail, 1 - tail])
    return len(effects), float(np.median(effects)), float(low), float(high)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Median SU&SD effect with a bootstrap confidence interval"
    )
    parser.add_argument(
        "results_path",
        nargs="?",
        default="results-2026/results.json",
        help="Results file (default: results-2026/results.json)",
    )
    parser.add_argument(
        "--resamples",
        type=int,
        default=DEFAULT_RESAMPLES,
        help=f"Number of bootstrap samples (default: {DEFAULT_RESAMPLES})",
    )
    parser.add_argument(
        "--confidence",
        type=float,
        default=0.95,
        help="Confidence level of the interval (default: 0.95)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed (default: {DEFAULT_SEED})",
    )
    args = parser.parse_args()

    num_reviews, median, low, high = median_effect(
        args.results_path,
        resamples=args.resamples,
        confidence=args.confidence,
        seed=args.seed,
    )
    print(
        f"Median effect of {num_reviews} reviews without flags: {median:+.1%} "
        f"({args.confidence:.0%} interval {low:+.1%} to {high:+.1%})"
    )
