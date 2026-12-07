import polars as pl


def result_table(results: pl.DataFrame) -> str:
    """Per-review results in Markdown, from outputs.load_results()."""

    header = "| Game | Review date | Era | SU&SD effect | Placebo p | Note | Plot |"
    separator = "| :--- | :---------: | :-- | -----------: | --------: | :--- | :--: |"
    rows = []

    for result in results.iter_rows(named=True):
        p_value = result["placebo_p_value"]
        note = ", ".join(
            flag
            for flag, is_set in (
                ("poor fit", result["poor_fit"]),
                ("short history", result["short_history"]),
            )
            if is_set
        )
        row = (
            f"| {{{{% game {result['bgg_id']} %}}}}{result['game']}{{{{% /game %}}}}"
            + f" | {result['review_date'].isoformat()}"
            + f" | {result['era']}"
            + f" | **{result['susd_effect_rel']:+.1%}**"
            + f" | {'–' if p_value is None else f'{p_value:.2f}'}"
            + f" | {note}"
            + f" | [[link]]({result['plot_path_synthetic_control']}) |"
        )
        rows.append(row)

    return "\n".join([header, separator, *rows])


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    from synthetic_control.data import DEFAULT_RANKINGS_DIR
    from synthetic_control.outputs import game_names, load_results

    parser = argparse.ArgumentParser(description="Print the results table in Markdown")
    parser.add_argument(
        "results_path",
        nargs="?",
        type=Path,
        default=Path("results-2026/results.json"),
        help="Results file (default: results-2026/results.json)",
    )
    parser.add_argument(
        "--rankings-dir",
        type=Path,
        default=DEFAULT_RANKINGS_DIR,
        help="Ranking snapshots, for the game names",
    )
    args = parser.parse_args()
    print(
        result_table(
            load_results(args.results_path, names=game_names(args.rankings_dir))
        )
    )
