"""How much the results depend on the random draw of control games.

Each review's control games are drawn at random, with a seed from the review's
position (see __main__). Rerunning the model with other seeds shows how much
the results move with that draw:

    uv run python -m synthetic_control.robustness run --seeds 101 202 303 404 505
    uv run python -m synthetic_control.robustness compare

`run` reruns the model once per seed, without the placebo test (it doesn't
change the effects or the flags), into runs/robustness/<seed>/, which isn't
tracked. `compare` compares every run there with the main results and writes
results-2026/robustness.md.
"""

import argparse
import logging
import subprocess
import sys
from pathlib import Path

import numpy as np
import polars as pl

from synthetic_control import init_logging
from synthetic_control.data import DEFAULT_RANKINGS_DIR
from synthetic_control.outputs import (
    DEFAULT_SEED,
    ERAS,
    MIN_ERA_REVIEWS,
    era_permutation_test,
    load_results,
)

LOGGER = logging.getLogger(__name__)

DEFAULT_SEEDS = (101, 202, 303, 404, 505)
DEFAULT_RUNS_DIR = Path("runs/robustness")
DEFAULT_RESULTS = Path("results-2026/results.json")


def run_seeds(
    seeds: tuple[int, ...],
    *,
    runs_dir: Path,
    data_dir: Path,
    rankings_dir: Path,
    jobs: int,
) -> None:
    """Rerun the model once per seed, each into runs_dir/<seed>/."""

    for seed in seeds:
        output_dir = runs_dir / str(seed)
        output_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            "-m",
            "synthetic_control",
            "--random-seed",
            str(seed),
            "--output-dir",
            str(output_dir),
            "--data-dir",
            str(data_dir),
            "--rankings-dir",
            str(rankings_dir),
            "--jobs",
            str(jobs),
        ]
        LOGGER.info("Running seed %d: %s", seed, " ".join(command))
        subprocess.run(command, check=True)


def summarise(results: pl.DataFrame, main: pl.DataFrame) -> dict[str, float]:
    """The summaries of one run, and per review how it compares to the main
    results (for the reviews in the summaries of both)."""

    summary = results.filter("in_summary")
    effects = summary["susd_effect_rel"].to_numpy()
    counts = dict(summary["era"].value_counts().iter_rows())
    tested_eras = [
        era.name for era in ERAS if counts.get(era.name, 0) >= MIN_ERA_REVIEWS
    ]
    tested = summary.filter(pl.col("era").is_in(tested_eras))
    row: dict[str, float] = {
        "reviews": len(summary),
        "median_effect": float(np.median(effects)),
        "share_positive": float(np.mean(effects > 0)),
        # The same permutations as in outputs.py, so the main run gives the
        # p-value of eras.md
        "era_p_value": era_permutation_test(
            tested["susd_effect_rel"].to_numpy(),
            tested["era"].to_numpy(),
            rng=np.random.default_rng(DEFAULT_SEED),
        ),
        **{
            era: float(
                np.median(summary.filter(pl.col("era") == era)["susd_effect_rel"])
            )
            for era in tested_eras
        },
    }

    both = main.filter("in_summary").join(
        summary.select("bgg_id", "video_id", pl.col("susd_effect_rel").alias("other")),
        on=["bgg_id", "video_id"],
    )
    # On the scale of actual / predicted new ratings
    main_log = np.log1p(both["susd_effect_rel"].to_numpy())
    other_log = np.log1p(both["other"].to_numpy())
    row |= {
        "reviews_in_both": len(both),
        "same_sign": float(np.mean(np.sign(main_log) == np.sign(other_log))),
        "median_change": float(np.median(np.abs(np.expm1(other_log - main_log)))),
        "correlation": float(np.corrcoef(main_log, other_log)[0, 1]),
    }
    return row


def compare(runs_dir: Path, main_path: Path) -> str:
    """Markdown table of the main results and every run in runs_dir, with the
    ranges over the reruns."""

    main = load_results(main_path)
    runs = {"Main results": main} | {
        f"Seed {path.name}": load_results(path / "results.json")
        for path in sorted(runs_dir.iterdir(), key=lambda path: path.name)
        if (path / "results.json").exists()
    }
    if len(runs) == 1:
        raise FileNotFoundError(f"No runs with a results.json in <{runs_dir}>")
    rows = {name: summarise(results, main) for name, results in runs.items()}
    eras = [era.name for era in ERAS if era.name in rows["Main results"]]

    def percent(value: float, sign: bool = True) -> str:
        return f"{value:+.1%}" if sign else f"{value:.0%}"

    header = [
        "Run",
        "Reviews",
        "Median effect",
        "Any increase",
        "Era test p",
        *eras,
        "Same sign as main",
        "Median change per review",
        "Correlation with main",
    ]
    lines = [
        "| " + " | ".join(header) + " |",
        "| :--- |" + " ---: |" * (len(header) - 1),
    ]
    for name, row in rows.items():
        main_row = name == "Main results"
        cells = [
            name,
            str(row["reviews"]),
            percent(row["median_effect"]),
            percent(row["share_positive"], sign=False),
            f"{row['era_p_value']:.2f}",
            *(percent(row[era]) if era in row else "–" for era in eras),
            "–" if main_row else percent(row["same_sign"], sign=False),
            "–" if main_row else percent(row["median_change"], sign=False),
            "–" if main_row else f"{row['correlation']:.2f}",
        ]
        lines.append("| " + " | ".join(cells) + " |")

    reruns = [row for name, row in rows.items() if name != "Main results"]

    def value_range(key: str, fmt) -> str:
        values = [row[key] for row in reruns if key in row]
        return f"{fmt(min(values))} to {fmt(max(values))}"

    def as_percent(value: float) -> str:
        return f"{value:+.0%}"

    def as_p(value: float) -> str:
        return f"{value:.2f}"

    notes = [
        f"Over the {len(reruns)} reruns: median effect {value_range('median_effect', as_percent)}, "
        f"era test p {value_range('era_p_value', as_p)}"
        + "".join(f", {era} {value_range(era, as_percent)}" for era in eras)
        + ".",
        "",
        (
            "Median effect, any increase and the era columns: the reviews in the summaries "
            "of each run. Era test: the permutation test of outputs.py over the eras with at "
            f"least {MIN_ERA_REVIEWS} reviews. Same sign, median change and correlation: per "
            "review in the summaries of both the run and the main results, on the scale of "
            "actual / predicted new ratings (median change: the median relative change of "
            "that ratio)."
        ),
    ]
    return "\n".join(lines) + "\n\n" + "\n".join(notes)


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Rerun the model with other random seeds and compare the runs"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="Rerun the model once per seed")
    run.add_argument(
        "--seeds",
        type=int,
        nargs="+",
        default=list(DEFAULT_SEEDS),
        help=f"Random seeds (default: {' '.join(map(str, DEFAULT_SEEDS))})",
    )
    run.add_argument("--data-dir", type=Path, default=Path("data"))
    run.add_argument("--rankings-dir", type=Path, default=DEFAULT_RANKINGS_DIR)
    run.add_argument(
        "--jobs",
        type=int,
        default=0,
        help="Reviews to process in parallel (default: 0, one per CPU)",
    )

    compare_parser = commands.add_parser(
        "compare", help="Compare the runs with the main results"
    )
    compare_parser.add_argument(
        "--results-path",
        type=Path,
        default=DEFAULT_RESULTS,
        help=f"Main results (default: {DEFAULT_RESULTS})",
    )
    compare_parser.add_argument(
        "--output",
        type=Path,
        help="Markdown file to write (default: robustness.md next to the main results)",
    )

    for command in (run, compare_parser):
        command.add_argument(
            "--runs-dir",
            type=Path,
            default=DEFAULT_RUNS_DIR,
            help=f"Directory of the runs, one per seed (default: {DEFAULT_RUNS_DIR})",
        )
    return parser.parse_args()


def _main():
    args = _parse_args()
    init_logging(logging.INFO)

    if args.command == "run":
        run_seeds(
            tuple(args.seeds),
            runs_dir=args.runs_dir,
            data_dir=args.data_dir,
            rankings_dir=args.rankings_dir,
            jobs=args.jobs,
        )
        return

    table = compare(args.runs_dir, args.results_path)
    output = args.output or args.results_path.parent / "robustness.md"
    output.write_text(table + "\n")
    LOGGER.info("Saved the comparison to <%s>", output)
    print(table)


if __name__ == "__main__":
    _main()
