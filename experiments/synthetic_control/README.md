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
* `<bgg_id>_<video_id>_ratings.svg`, `<bgg_id>_<video_id>_synthetic_control.svg` and `<bgg_id>_<video_id>_susd_effect.svg` (the effect over time) per review (without `_<video_id>` for the 2024 article's reviews).

The review date is the date of the YouTube upload (UTC). The plots and `results.json` name the game as in the newest ranking snapshot and data dump (see `--rankings-dir`); `results.json` also keeps the video's title. Reviews whose window isn't fully covered by the data are skipped, as are games without any count before the review.

The model fits the game's new ratings per day before the review (averaged over the last 7 days), not its count, so the synthetic game has to match the game's trend up to the review, e.g. a slowdown after its release, and a game with many ratings doesn't need control games of the same size:

* **Control games:** up to 300 games, drawn at random from those with a count on every day before the review whose increase over that time is more than zero, but less than twice the game's. Control games also need a similar trend: the share of their increase that falls into the second half of the time before the review (0.5 for steady growth, less for a slowdown) is within 0.1 of the game's (`--no-match-trend` turns this off). The closer a game's increase and trend to the reviewed game's, the more likely it's drawn. Games reviewed by SU&SD (anywhere in the video table) are never control games.
* **Fit:** the synthetic game's daily rate is a convex combination of the control games' daily rates (non-negative weights that sum to one, fitted with SLSQP). The prediction after the review is the game's count on the day before the review plus the weighted new ratings of the control games since then. `--min-effective-controls` keeps the fit from resting on a few control games: the effective number of control games, 1 / sum(weights²), has to be at least this (equal weights on k games give k).
* **Flags:** `results.json` stores the fit error (the RMSE of the daily rates before the review divided by the game's mean daily rate) and the effective number of control games, and flags a poor fit (`poor_fit`, above `--max-fit-error`) and a short history (`short_history`, counts on fewer than `--min-history-days` days before the review). Flagged results are kept, the log warns about them.

Games that didn't grow before the review, or have no control games, are skipped. With `--reviews-2023`, it runs the 22 reviews from the 2024 article instead (hard-coded in `synthetic_control/reviews.py`), e.g. to compare with that article's numbers.

`results/` holds the outputs of the 2024 article and is left as it is.

Main options:

| Option | Default | Meaning |
| :----- | :------ | :------ |
| `--mode` | `ratings` | `ratings` (BGG ratings) or `collections` (collection items, as in the 2024 article) |
| `--videos-file` | `videos/shutupandsitdown.csv` | Video table with the selected reviews |
| `--rankings-dir` | `../../../bgg-ranking-historicals` | Ranking snapshots, for the game names |
| `--reviews-2023` | off | Only run the 22 reviews from the 2024 article |
| `--random-seed` | 11 | Seed for sampling the control games |
| `--days-before`, `--days-after` | 90, 60 | Window around the review |
| `--match-trend`, `--no-match-trend` | on | Also draw control games by their trend before the review |
| `--min-effective-controls` | 1 | Spread the weights over at least this effective number of control games (1: no constraint) |
| `--max-fit-error` | 0.5 | Flag a poor fit above this fit error |
| `--min-history-days` | 30 | Flag a short history if the game has counts on fewer days before the review |
| `--placebo BGG_ID` | none | Run the placebo test for this review (repeat for several) |
| `--placebo-all` | off | Run the placebo test for every review |
| `--placebo-games` | 128 | Number of placebo games with a good fit in the placebo test |
| `--placebo-max-error` | 0.5 | Ignore placebo games with a fit error above this and draw another control game instead |
| `--jobs` | 1 | Number of reviews to process in parallel (0: one per CPU); the results are the same |
| `--output-dir` | `results-2026` | Where to write plots and results |
| `--plot-dir`, `--results-path` | the output directory | Override where plots and results go |

### Placebo test

The placebo test ([Abadie, Diamond & Hainmueller 2010](https://doi.org/10.1198/jasa.2009.ap08746)) pretends that games from the control group got the same review on the same day, and fits the same model for each of them. If the real game's effect is large compared to these placebo effects, it is unlikely to be down to chance. Placebo games are drawn from the control group in random order until `--placebo-games` of them have a fit error of at most `--placebo-max-error` (the others are ignored, as their effect is mostly noise), or the control group is used up. The comparison is in extra ratings, not relative to the new ratings: the control games are of a similar size anyway, and the game's relative effect can't reach 100%, as its new ratings include the effect, while a placebo game's can. For each game passed with `--placebo` (or every review with `--placebo-all`), the log reports how many placebo games show a larger effect, `results.json` stores the counts, and one more plot is written: `<bgg_id>_susd_effect_placebo.svg` (the effect over time with the placebo effects behind it).

## 3. Article outputs

```bash
uv run python -m synthetic_control.outputs
```

Reads `results-2026/results.json` and writes next to it:

* `susd_effect.csv`: the results per review for download, with the game's name, the era and the placebo p-value;
* `reviews.md`: the same as a Markdown table, with links to the plots;
* `susd_effect_trend.svg` and `.png`: the main chart, one dot per review, the median of the reviews in a 12-month window centred on each month (months with fewer than 10 reviews are left out) with a 95% bootstrap interval, dashed lines between the eras, and a dotted line where Tom left (end of Sep 2026, too recent for an era of its own);
* `eras.md`: per era and for all reviews, the number of reviews, the median effect with a 95% bootstrap interval (10,000 resamples), the median number of extra ratings, the share with a positive effect, the share that beat their placebos (p < 0.05) and a permutation test on the era labels (10,000 permutations, the statistic is the sum of the eras' squared differences between their median and the overall median, weighted by their number of reviews);
* `top_effects.md`: the 10 largest relative effects among reviews with at least `--min-new-ratings` (100) new ratings;
* `reviews_2023.md`: the 2024 article's reviews (from `results/results.json`, which counted collection items) next to the new results.

Reviews with a poor fit or a short history are in the CSV and `reviews.md`, but left out of everything else. The placebo p-value is (placebo games with at least the game's effect + 1) / (placebo games + 1), so it needs a run with `--placebo-all`. It's left out for reviews with fewer than 20 placebo games, where it can't get below 0.05. The eras are defined in `synthetic_control/outputs.py`; the last one is marked preliminary. Game names come from the newest ranking snapshot and data dump, see `--rankings-dir`.

```bash
uv run python -m synthetic_control.table     # results table in Markdown
uv run python -m synthetic_control.markdown  # model weights of John Company
```

Both read `results-2026/results.json` by default and the game names from the ranking snapshots; pass another results file (e.g. `results/results.json` for the 2024 article) as an argument to `table` or with `--results-file` to `markdown`. The plots and results get into the article via [`asset-links.yaml`](../../asset-links.yaml) and [`sync_assets.py`](../../sync_assets.py) at the root of the repository.
