# Synthetic control: the SU&SD effect

Code for [Measuring the Shut Up & Sit Down effect](../../content/posts/susd_effect/index.md) and its follow-up ([#220](https://gitlab.com/recommend.games/blog/-/work_items/220)). For every game SU&SD reviewed, it builds a "synthetic" version of the game from other games' BGG numbers before the review, and measures the effect of the review as the difference between the real and the synthetic game afterwards.

All commands run from this directory.

## Setup

```bash
uv sync
```

## Inputs

* **BGG ranking snapshots** from [bgg-ranking-historicals](https://github.com/beefsack/bgg-ranking-historicals): one CSV per snapshot, with the number of ratings ("Users rated") of every ranked game. Expected next to this repository, i.e. at `../../../bgg-ranking-historicals`.
* **BGG collection items** (`bgg_RatingItem.jl`) from the Recommend.Games scraper, expected at `../../../board-game-data/scraped/bgg_RatingItem.jl`. Only used for the "collections" mode of the 2024 article.
* **SU&SD videos**: see [`videos/README.md`](videos/README.md) for how the video tables are pulled from YouTube and the SU&SD website, and which videos count as reviews.

## 1. Prepare the time series

```bash
uv run python -m synthetic_control.data
```

Turns the inputs into one row per game and day with a count: `data/num_ratings.parquet` from the ranking snapshots and `data/num_collections.parquet` from the collection items. Inputs that don't exist are skipped. Use `--rankings-dir` and `--ratings-file` for other locations (e.g. when working in a git worktree), `--min-date` to process less data.

The ranking snapshots come from the top level of the rankings directory and two subdirectories: `partial/` holds incomplete snapshots (their rows are valid, but games are missing, usually all below some rank), `dumps/` BGG's official data dumps (different column names, and unranked games too; expansions and rows without any ratings are skipped). `--subdirs` sets which subdirectories to read. Only games with at least `--min-ratings` ratings (default 1) on some day are kept. If there are several snapshots on one day, a game's highest count is used.

Missing values are only filled in when the model reads the days around a review: a game's count on a day without a value is interpolated linearly between the surrounding days, by date, and carried forward after its last value.

## 2. Run the synthetic control

```bash
uv run python -m synthetic_control --placebo 332686
```

Fits a synthetic control for every review selected in the video table (`include` is true, see [`videos/README.md`](videos/README.md)) and writes to `results-2026/`:

* `results.json`: effect, fit and model weights per review;
* `<bgg_id>_<video_id>_ratings.svg` and `<bgg_id>_<video_id>_synthetic_control.svg` per review (without `_<video_id>` for the 2024 article's reviews).

The review date is the date of the YouTube upload (UTC). Reviews whose window isn't fully covered by the data are skipped, as are games without any count before the review. With `--reviews-2023`, it runs the 22 reviews from the 2024 article instead (hard-coded in `synthetic_control/reviews.py`), e.g. to compare with that article's numbers.

`results/` holds the outputs of the 2024 article and is left as it is.

Main options:

| Option | Default | Meaning |
| :----- | :------ | :------ |
| `--mode` | `ratings` | `ratings` (BGG ratings) or `collections` (collection items, as in the 2024 article) |
| `--videos-file` | `videos/shutupandsitdown.csv` | Video table with the selected reviews |
| `--reviews-2023` | off | Only run the 22 reviews from the 2024 article |
| `--random-seed` | 11 | Seed for sampling the control games |
| `--days-before`, `--days-after` | 90, 60 | Window around the review |
| `--threshold-rmse-slsqp` | 0.03 | Above this normalised fit error, fall back from the convex combination (SLSQP) to ridge regression |
| `--placebo BGG_ID` | none | Run the placebo test for this review (repeat for several) |
| `--placebo-games` | 128 | Number of control games in the placebo test |
| `--placebo-max-error` | 0.01 | Ignore placebo games with a normalised fit error above this |
| `--output-dir` | `results-2026` | Where to write plots and results |
| `--plot-dir`, `--results-path` | the output directory | Override where plots and results go |

### Placebo test

The placebo test ([Abadie, Diamond & Hainmueller 2010](https://doi.org/10.1198/jasa.2009.ap08746)) pretends that games from the control group got the same review on the same day, and fits the same model for each of them. If the real game's effect is large compared to these placebo effects, it is unlikely to be down to chance. For each game passed with `--placebo`, the log reports how many placebo games show a larger effect, `results.json` stores the counts, and two more plots are written: `<bgg_id>_susd_effect.svg` (the effect over time) and `<bgg_id>_susd_effect_placebo.svg` (the same with the placebo effects behind it).

## 3. Article snippets and assets

```bash
uv run python -m synthetic_control.table     # results table in Markdown
uv run python -m synthetic_control.markdown  # model weights of John Company, needs bgg_GameItem.jl
```

Both read `results-2026/results.json` by default; pass another results file (e.g. `results/results.json` for the 2024 article) as an argument to `table` or with `--results-file` to `markdown`. The plots and results get into the article via [`asset-links.yaml`](../../asset-links.yaml) and [`sync_assets.py`](../../sync_assets.py) at the root of the repository.
