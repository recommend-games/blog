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

The results in `results-2026/` come from a run with the placebo test for every review and 100 placebo games each:

```bash
uv run python -m synthetic_control --placebo-all --placebo-games 100 --jobs 0
```

Fits a synthetic control for every review selected in the video table (`include` is true, see [`videos/README.md`](videos/README.md)) and writes to `results-2026/`:

* `results.json`: effect, fit and model weights per review;
* `<bgg_id>_<video_id>_ratings.svg`, `<bgg_id>_<video_id>_synthetic_control.svg` and `<bgg_id>_<video_id>_susd_effect.svg` (the effect over time) per review (without `_<video_id>` for the 2024 article's reviews).

The review date is the date of the YouTube upload (UTC). The plots and `results.json` name the game as in the newest ranking snapshot and data dump (see `--rankings-dir`); `results.json` also keeps the video's title. Reviews whose window isn't fully covered by the data are skipped, as are games without any count before the review.

The model fits the game's new ratings per day before the review (averaged over the last 7 days), not its count, so the synthetic game has to match the game's trend up to the review, e.g. a slowdown after its release, and a game with many ratings doesn't need control games of the same size:

* **Control games:** up to 300 games, drawn at random from those with a count on every day before the review whose increase over that time is more than zero, but less than twice the game's. Control games also need a similar trend: the share of their increase that falls into the second half of the time before the review (0.5 for steady growth, less for a slowdown) is within 0.1 of the game's (`--no-match-trend` turns this off). The closer a game's increase and trend to the reviewed game's, the more likely it's drawn. Games reviewed by SU&SD (anywhere in the video table) are never control games, nor are games whose count is irregular anywhere in the window: from one day to the next, it rises by more than 10 times the game's median new ratings per day in the window plus 20, or falls by more than 20. That's not a change in demand, but e.g. BGG merging two entries (Age of War jumps from 1,086 to 9,197 ratings in a day) or removing a burst of spam ratings. A control game's jump would carry over to the synthetic game. This leaves out a few dozen of tens of thousands of games per window, and also applies to the placebo games and their control games.
* **Fit:** the synthetic game's daily rate is a convex combination of the control games' daily rates (non-negative weights that sum to one, fitted with SLSQP). The prediction after the review is the game's count on the day before the review plus the weighted new ratings of the control games since then. `--min-effective-controls` keeps the fit from resting on a few control games: the effective number of control games, 1 / sum(weights²), has to be at least this (equal weights on k games give k).
* **Effect:** the game's count at the end of the window minus the synthetic count (`susd_effect`, extra ratings), and the same relative to the new ratings the synthetic game predicts after the review (`susd_effect_rel`). The prediction doesn't depend on the review, so the relative effect runs from -100% (no new ratings at all) upwards, and +100% means twice the predicted new ratings; on a log scale, half and twice the prediction are equally far from it. (The 2024 article divided by the game's actual new ratings instead, which include the effect itself, so its relative effects stayed below +100% and were unbounded below.)
* **Flags:** a review only measures the SU&SD effect if the game had a stable trend before the review and the synthetic game followed it. `results.json` stores the measures and flags for this, all from the time before the review, so they can't select by the effect:
  * a poor fit (`poor_fit`): the fit error, the RMSE of the daily rates divided by the game's mean daily rate, is above `--max-fit-error`, and the RMSE of the daily rates (`fit_error_ratings`) is more than `--min-fit-error` ratings per day. (A game with a few ratings per week gets them one at a time on random days, which no synthetic game can or should follow: its fit error is large from this alone, e.g. 0.74 for The Old King's Crown, with 0.36 new ratings per day before the review, although the synthetic game follows it as well as one can.);
  * a short history (`short_history`): counts on fewer than `--min-history-days` days;
  * a poor fit of the counts (`poor_count_fit`): the RMSE of the gap between the game's and the synthetic count is more than `--max-count-gap` times the game's increase (`count_gap`) and more than `--min-count-gap` ratings (`count_gap_ratings`), i.e. the synthetic game visibly drifts away from the game, although the daily rates may fit well enough on average. (For games with few ratings, a gap of a few ratings is a large share of their increase, but invisible in the plots.);
  * few control games (`few_controls`): fewer than `--few-controls-below` effective control games, i.e. the synthetic game is essentially one other game;
  * another review of the same game in the window (`other_review_in_window`).

  Flagged results are kept, the log warns about them. The thresholds were set by looking at the plots of the reviews closest to them on either side, so that the flags leave out the reviews whose plots show no defensible measure, and only those.

  Reviews shortly after a game's release are not flagged as such: where the synthetic game follows the game's steep rise and slowdown before the review, the effect is as clear as for any other review. `results.json` keeps the count at the review relative to the first count in the window (`growth_ratio`) as a measure of how recently the game took off. For these reviews, the effect of the review can't be fully told apart from the effect of the release, if the two coincide.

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
| `--max-fit-error` | 0.7 | Flag a poor fit above this fit error |
| `--min-fit-error` | 0.5 | ... and only if the RMSE of the daily rates is also more than this many ratings per day |
| `--min-history-days` | 25 | Flag a short history if the game has counts on fewer days before the review |
| `--max-count-gap` | 0.03 | Flag a poor fit of the counts above this gap relative to the game's increase |
| `--min-count-gap` | 10 | ... and only if the gap is also more than this many ratings |
| `--few-controls-below` | 1.25 | Flag few control games below this effective number of control games |
| `--placebo BGG_ID` | none | Run the placebo test for this review (repeat for several) |
| `--placebo-all` | off | Run the placebo test for every review |
| `--placebo-games` | 128 | Number of placebo games without flags in the placebo test |
| `--jobs` | 1 | Number of reviews to process in parallel (0: one per CPU); the results are the same |
| `--output-dir` | `results-2026` | Where to write plots and results |
| `--plot-dir`, `--results-path` | the output directory | Override where plots and results go |

### Placebo test

The placebo test ([Abadie, Diamond & Hainmueller 2010](https://doi.org/10.1198/jasa.2009.ap08746)) pretends that games from the control group got the same review on the same day, and fits the same model for each of them. If the real game's effect is large compared to these placebo effects, it is unlikely to be down to chance. Placebo games are drawn from the control group in random order until `--placebo-games` of them have none of the flags a review would get with the same thresholds (the others are ignored: a placebo fit that couldn't measure the effect of a review would only add noise to the comparison), or the control group is used up. As the control games had a count on every day before the review, a short history doesn't occur for them, nor do other reviews. The comparison is in extra ratings: the control games are of a similar size anyway. For each game passed with `--placebo` (or every review with `--placebo-all`), the log reports how many placebo games show a larger effect (the others show a smaller one), `results.json` stores both counts (`placebo_games`, `placebo_larger_effect`), and one more plot is written: `<bgg_id>_<video_id>_susd_effect_placebo.svg` (the effect over time with the placebo effects behind it).

## 3. Article outputs

```bash
uv run python -m synthetic_control.outputs
```

Reads `results-2026/results.json` and writes next to it:

* `susd_effect.csv`: the results per review for download, with the game's name, the era, the video's YouTube views and length, the measures behind the flags, the reasons a review is left out of the summaries (`exclusion`) and the placebo p-values;
* `reviews.md`: the same as a Markdown table, with both placebo p-values and links to the synthetic control and the placebo plot (– where there's none);
* `susd_effect_trend.svg` and `.png`: the main chart. At the top, one dot per review on a log scale of the relative effect, coloured by its placebo test (significantly more ratings, significantly fewer ratings or no significant effect), its area by the video's YouTube views; at the bottom, the shares of reviews with significantly more and significantly fewer ratings in a 24-month window centred on each month, with 95% Wilson intervals (gaps where the window holds fewer than 10 reviews), against the 5% chance alone gives. Both with dashed lines between the eras;
* `susd_views.svg` and `.png`: reach and influence. At the top, the YouTube views of every review (the ones left out of the summaries as rings: the views don't depend on the model), at the bottom the extra ratings per 1,000 views of the reviews in the summaries; the dots as in the main chart, both with their median in a 12-month window centred on each month (gaps with fewer than 5 reviews) and the eras;
* `susd_effect_by_size.svg`, `susd_effect_by_length.svg` and `susd_effect_by_views.svg` (and `.png`): the relative effect of the reviews in the summaries against the game's ratings before the review, the review's length and its views, one chart each, the dots as in the main chart, with Spearman's rank correlation;
* `susd_effect_trend.json`, `susd_views.json` and `susd_effect_by_*.json`: interactive Bokeh versions of the same charts (`synthetic_control/interactive.py`) for the blog's `bokeh` shortcode, from the same data in the same run: a tooltip with the review's numbers on hover, a click on a dot puts links to the review on YouTube and on the SU&SD website and to the game on Recommend.Games in a line under the chart (hover tooltips can't hold clickable links), the groups hidden by clicking the legend. They stretch to the page's width; the legend entries are shorter than in the static charts so that the legend fits on a phone. The post loads the BokehJS version of the `bokeh` package (3.10.2) from the CDN;
* `angles.md`: the rank correlations behind the views and factors charts, a least-squares regression of log(1 + relative effect) on log10 of the ratings before the review, of the length and of the views and the years since the first review, and the median views and extra ratings per 1,000 views per era;
* `eras.md`: per era (with at least 5 reviews in the summaries, see `MIN_ERA_REVIEWS`) and for all reviews, the number of reviews, the median effect with a 95% bootstrap interval (10,000 resamples), the median number of extra ratings, the share with any increase, the shares with significantly more and significantly fewer ratings and with either (the effect is larger, or smaller, than nearly all placebo effects, p < 0.05; chance alone gives 5% each) and a permutation test on the era labels (10,000 permutations, the statistic is the sum of the eras' squared differences between their median and the overall median, weighted by their number of reviews);
* `top_effects.md`: the 10 largest relative effects among reviews with at least `--min-new-ratings` (100) new ratings;
* `reviews_2023.md`: the 2024 article's reviews (from `results/results.json`, which counted collection items) next to the new results, with both placebo p-values.

Reviews with any flag (see section 2) are in the CSV and `reviews.md`, with the reasons, but left out of everything else. The placebo p-value is (placebo games with at least the game's effect + 1) / (placebo games + 1), so it needs a run with `--placebo-all`; the lower one (`placebo_p_value_lower`) is the same for at most the game's effect. They're left out for reviews with fewer than 20 placebo games, where they can't get below 0.05. The eras are defined in `synthetic_control/outputs.py` by the team: Quinns, Paul & Matt until Paul left (October 2018), Quinns & Matt until Tom joined (May 2020), Quinns, Matt & Tom until Quinns scaled down (February 2024), Matt & Tom until Tom left (end of September 2026), and Matt since, marked preliminary. The charts over time mark them with dashed lines; the last one only by "Tom leaves", as it's too short for a row in the era table. The views and lengths come from the video table (`--videos-file`); the views are those when the YouTube data was fetched, so older videos had longer to collect them. Game names come from the newest ranking snapshot and data dump, see `--rankings-dir`.

```bash
uv run python -m synthetic_control.table     # results table in Markdown
uv run python -m synthetic_control.markdown  # model weights of John Company
```

Both read `results-2026/results.json` by default and the game names from the ranking snapshots; pass another results file (e.g. `results/results.json` for the 2024 article) as an argument to `table` or with `--results-file` to `markdown`. The plots and results get into the article via [`asset-links.yaml`](../../asset-links.yaml) and [`sync_assets.py`](../../sync_assets.py) at the root of the repository.

## 4. Robustness and BGG's own growth

Two checks behind statements in the article.

```bash
uv run python -m synthetic_control.robustness run --seeds 101 202 303 404 505
uv run python -m synthetic_control.robustness compare
```

The control games of each synthetic twin are drawn at random, with a seed from the review's position. `run` reruns the model once per seed, without the placebo test (it doesn't change the effects or the flags), into `runs/robustness/<seed>/`, which isn't tracked; with one process per CPU, a run takes a few minutes. `compare` compares every run there with `results-2026/results.json` and writes `results-2026/robustness.md`: per run the reviews in the summaries, the median effect, the share with any increase, the permutation test across the eras and the eras' median effects, and per review against the main results how often the effect keeps its sign, its median relative change and the correlation, on the scale of actual / predicted new ratings.

```bash
uv run python -m synthetic_control.growth
```

Counts BGG's new ratings per year and per era from `data/num_ratings.parquet` and writes `results-2026/bgg_growth.md`, with the median extra ratings per 1,000 views per era as they are and divided by BGG's growth since the first era. Only the ratings beyond each game's 30th count: from September 2024 on, the data dumps add the games with fewer than 30 ratings, which the ranking snapshots before them didn't have, so this keeps the coverage the same over the years.
