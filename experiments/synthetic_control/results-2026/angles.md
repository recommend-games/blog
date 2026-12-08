## Rank correlations

| Measure | Against | Reviews | Spearman's ρ | p |
| :--- | :--- | ---: | ---: | ---: |
| Relative effect | Ratings before the review | 151 | **-0.44** | 0.000 |
| Relative effect | Length of the review (minutes) | 151 | **-0.04** | 0.594 |
| Relative effect | YouTube views | 151 | **+0.07** | 0.360 |
| Relative effect | Review date | 151 | **-0.04** | 0.644 |
| Views (all reviews) | Review date | 206 | **-0.46** | 0.000 |
| Extra ratings per 1,000 views | Review date | 151 | **+0.20** | 0.015 |

The relative effect, the length and the extra ratings per 1,000 views are for the reviews in the summaries, the views over time for all reviews. The views are those as of December 2026: older videos had longer to collect them.

## Regression

log(1 + relative effect) on these terms, least squares over 151 reviews in the summaries, R² = 0.30:

| Term | Coefficient | 95% interval | p |
| :--- | ---: | :---: | ---: |
| log10 ratings before the review | **-0.513** | -0.643 to -0.382 | 0.000 |
| log10 length (minutes) | **-0.179** | -0.902 to +0.544 | 0.625 |
| log10 views | **+0.581** | +0.135 to +1.027 | 0.011 |
| Years since the first review | **-0.004** | -0.046 to +0.038 | 0.866 |

For a log10 term, ten times as much goes with exp(coefficient) times the actual / predicted new ratings, the other terms being equal.

## Views per era

| Era | Reviews | Median views | In the summaries | Median extra ratings per 1,000 views |
| :--- | ---: | ---: | ---: | ---: |
| Quinns, Paul & Matt | 37 | 266k | 23 | +0.17 |
| Quinns & Matt | 38 | 253k | 30 | +0.09 |
| Quinns, Matt & Tom | 84 | 167k | 59 | +0.30 |
| Matt & Tom | 46 | 127k | 38 | +0.45 |
| All | 206 | 192k | 151 | +0.23 |

Eras with fewer than 5 reviews have no row.
