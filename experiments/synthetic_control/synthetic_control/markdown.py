import json
from pathlib import Path


def markdown_function(
    bgg_id: int,
    results_file: str | Path,
    names: dict[int, str],
) -> str:
    """The game's synthetic control model as a Markdown list of weighted games.

    names maps BGG IDs to game names, see outputs.game_names().
    """

    results_file = Path(results_file).resolve()

    with results_file.open("r") as f:
        results = json.load(f)

    game_result = next(
        (result for result in results if result["game_data"]["bgg_id"] == bgg_id),
        None,
    )

    if not game_result:
        raise ValueError(f"Game with bgg_id <{bgg_id}> not found in <{results_file}>")

    game_model = {int(k): float(v) for k, v in game_result["model"].items()}

    missing = game_model.keys() - names.keys()
    if missing:
        raise ValueError(f"No names for the games {sorted(missing)}")

    model_strs = (
        f"* \\\\({'+' if v > 0 else '-'} {abs(100 * v):.1f}\\\\%\\\\) * {{{{% game {k} %}}}}{names[k]}{{{{% /game %}}}}"
        for k, v in game_model.items()
    )

    return "\n".join(model_strs)


if __name__ == "__main__":
    import argparse

    from synthetic_control.data import DEFAULT_RANKINGS_DIR
    from synthetic_control.outputs import game_names

    parser = argparse.ArgumentParser(
        description="Print a game's synthetic control model in Markdown"
    )
    parser.add_argument(
        "--bgg-id", type=int, default=332686, help="Game (default: John Company)"
    )
    parser.add_argument(
        "--results-file",
        default="results-2026/results.json",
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
        markdown_function(
            bgg_id=args.bgg_id,
            results_file=args.results_file,
            names=game_names(args.rankings_dir),
        )
    )
