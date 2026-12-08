"""Interactive Bokeh versions of the article's charts, for the blog's bokeh shortcode.

Built from the same data as the matplotlib charts in outputs.py: one dot per
review, coloured by its placebo test, its area by the video's YouTube views,
with a tooltip on hover; a click on a dot puts links to the review on YouTube
and on the SU&SD website and to the game on Recommend.Games in a line under
the chart (hover tooltips can't hold clickable links). Each chart is written
as a JSON file (bokeh.embed.json_item) next to the static ones.
"""

import json
import logging
import math
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from bokeh.core.types import ID
from bokeh.embed import json_item
from bokeh.layouts import column
from bokeh.models import (
    ColumnDataSource,
    CustomJSTickFormatter,
    FixedTicker,
    HoverTool,
    NumeralTickFormatter,
    TapTool,
)
from bokeh.models.annotations import Label, Legend, LegendItem, Span, Title
from bokeh.models.callbacks import CustomJS
from bokeh.models.renderers import DataRenderer, GlyphRenderer
from bokeh.models.widgets import Div
from bokeh.plotting import figure
from scipy.stats import spearmanr

from synthetic_control.outputs import (
    ERAS,
    FACTORS,
    ROLLING_WINDOW_MONTHS,
    SIGNIFICANCE_COLOURS,
    SIGNIFICANCE_LEVEL,
    VIEWS_WINDOW_MONTHS,
    Factor,
    _per_thousand_views,
    rolling_median,
    with_significance,
)

LOGGER = logging.getLogger(__name__)

# Diameter in pixels of the dot of a review with REFERENCE_VIEWS views; the
# area grows with the views, as in the static charts
REFERENCE_VIEWS = 200_000
REFERENCE_SIZE = 9
MIN_SIZE = 4
ERA_COLOUR = "purple"
LEFT_OUT = "Left out of the summaries"
# Shorter legend entries than in the static charts, so that the legend fits on
# a phone in two columns
LEGEND_TITLE = "Significant effect (placebo test)"
LEGEND_LABELS = {
    "Significantly more ratings": "More ratings",
    "Significantly fewer ratings": "Fewer ratings",
    "No significant effect": "Neither",
    LEFT_OUT: "Left out",
}
TOOLS = "pan,box_zoom,wheel_zoom,reset,save"
# Ticks of the effect axis, actual / predicted new ratings
EFFECT_TICKS = [0.25, 0.5, 0.75, 1, 1.5, 2, 4, 8, 16]
# Tick labels of the effect axis; a new formatter for every chart, as a Bokeh
# model can only belong to one
EFFECT_FORMATTER_CODE = """
    const effect = Math.round((tick - 1) * 100);
    return effect > 0 ? `+${effect}%` : `${effect}%`;
    """
TOOLTIPS = [
    ("Game", "@game"),
    ("Review", "@review_label"),
    ("Video", "@video_title"),
    ("Line-up", "@era"),
    ("SU&SD effect", "@effect_label"),
    ("New ratings", "@new_ratings_label"),
    ("Ratings before", "@ratings_before_label"),
    ("Placebo test", "@placebo_label"),
    ("YouTube views", "@views_label (@duration_label)"),
]


def _dot_sizes(views: pl.Series) -> np.ndarray:
    """Diameters with the area proportional to the views."""

    return np.maximum(
        REFERENCE_SIZE * np.sqrt(views.fill_null(0).to_numpy() / REFERENCE_VIEWS),
        MIN_SIZE,
    )


def _percent(value: float | None) -> str:
    return "–" if value is None else f"{value:+.0%}"


def review_source_data(results: pl.DataFrame) -> pl.DataFrame:
    """One row per review with the columns the charts and tooltips use."""

    reviews = _per_thousand_views(with_significance(results)).with_columns(
        effect_ratio=1 + pl.col("susd_effect_rel"),
        group=pl.when(pl.col("in_summary"))
        .then(pl.col("significance"))
        .otherwise(pl.lit(LEFT_OUT)),
    )
    rows = []
    for row in reviews.iter_rows(named=True):
        p_value = (
            row["placebo_p_value"]
            if row["significance"] != "Significantly fewer ratings"
            else row["placebo_p_value_lower"]
        )
        placebo = (
            f"{row['significance']} (p = {p_value:.2f})" if p_value is not None else "–"
        )
        rows.append(
            {
                "review_label": row["review_date"].isoformat(),
                "effect_label": _percent(row["susd_effect_rel"]),
                "new_ratings_label": (
                    f"{row['new_ratings']:,} (predicted: "
                    f"{row['new_ratings_predicted']:,}, extra: "
                    f"{row['susd_effect']:+,})"
                ),
                "ratings_before_label": f"{row['num_ratings_before_review']:,}",
                "placebo_label": (
                    placebo if row["in_summary"] else f"Left out ({row['exclusion']})"
                ),
                "views_label": (
                    f"{row['views']:,}" if row["views"] is not None else "–"
                ),
                "duration_label": (
                    f"{round(row['duration_minutes'])} min"
                    if row["duration_minutes"] is not None
                    else "–"
                ),
            }
        )
    return pl.concat([reviews, pl.DataFrame(rows)], how="horizontal").with_columns(
        size=pl.Series(_dot_sizes(reviews["views"])),
        review_time=pl.col("review_date").cast(pl.Datetime("ms")),
    )


def _source(frame: pl.DataFrame) -> ColumnDataSource:
    columns = [
        "game",
        "bgg_id",
        "video_id",
        "video_title",
        "era",
        "review_time",
        "review_label",
        "effect_ratio",
        "effect_label",
        "new_ratings_label",
        "ratings_before_label",
        "placebo_label",
        "views",
        "views_label",
        "duration_minutes",
        "duration_label",
        "num_ratings_before_review",
        "extra_ratings_per_1000_views",
        "size",
        "website_url",
    ]
    data: dict[str, Any] = {}
    for name in columns:
        series = frame[name]
        if series.dtype == pl.Datetime("ms"):
            data[name] = series.to_numpy()
        else:
            data[name] = series.to_list()
    return ColumnDataSource(data)


def _figure(**kwargs) -> figure:
    plot = figure(
        sizing_mode="stretch_width",
        tools=TOOLS,
        toolbar_location="above",
        **kwargs,
    )
    assert isinstance(plot.title, Title)
    plot.title.text_font_size = "12pt"
    return plot


def selection_style(style: dict[str, Any]) -> dict[str, Any]:
    """The selected review (see _link_panel) gets a black outline, the others
    keep their look."""

    return {
        "selection_line_color": "black",
        "selection_line_width": 2,
        "selection_line_alpha": 1,
        **{f"nonselection_{key}": value for key, value in style.items()},
    }


def _scatter_reviews(
    plot: figure,
    reviews: pl.DataFrame,
    x: str,
    y: str,
    *,
    left_out: bool = False,
) -> dict[str, tuple[GlyphRenderer, int]]:
    """The dots of the reviews, coloured by their placebo test, with hover and
    tap; with left_out, the reviews left out of the summaries as rings.
    Returns the renderer and the number of reviews per group."""

    groups_renderers = {}
    groups = [*([LEFT_OUT] if left_out else []), *SIGNIFICANCE_COLOURS]
    for group in groups:
        frame = reviews.filter(pl.col("group") == group).drop_nulls([x, y])
        if frame.is_empty():
            continue
        style: dict[str, Any] = (
            {"fill_alpha": 0, "line_color": "grey", "line_alpha": 0.8}
            if group == LEFT_OUT
            else {
                "fill_color": SIGNIFICANCE_COLOURS[group],
                "fill_alpha": 0.65,
                "line_color": "white",
                "line_width": 0.5,
            }
        )
        renderer = plot.scatter(
            x=x,
            y=y,
            size="size",
            source=_source(frame),
            hover_fill_alpha=1,
            hover_line_color="black",
            **selection_style(style),
            **style,
        )
        groups_renderers[group] = (renderer, len(frame))
    renderers: list[DataRenderer] = [
        renderer for renderer, _ in groups_renderers.values()
    ]
    plot.add_tools(HoverTool(renderers=renderers, tooltips=TOOLTIPS))
    plot.add_tools(TapTool(renderers=renderers))
    return groups_renderers


LINK_PANEL_DEFAULT = (
    "Click a dot for links to the review on YouTube and on shutupandsitdown.com, "
    "and to the game on Recommend.Games."
)
LINK_PANEL_CODE = """
const escape = (text) => String(text).replace(
    /[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]
);
const link = (url, text) =>
    `<a href="${escape(url)}" target="_blank" rel="noopener">${text}</a>`;
let html = default_text;
for (const source of sources) {
    const indices = source.selected.indices;
    if (indices.length === 0) {
        continue;
    }
    const data = source.data;
    const i = indices[0];
    const links = [
        link(`https://www.youtube.com/watch?v=${data.video_id[i]}`, "Watch on YouTube"),
    ];
    if (data.website_url[i]) {
        links.push(link(data.website_url[i], "Read on shutupandsitdown.com"));
    }
    links.push(
        link(`https://recommend.games/#/game/${data.bgg_id[i]}`, "Game on Recommend.Games")
    );
    html = `<b>${escape(data.game[i])}</b>, reviewed on ${escape(data.review_label[i])}: `
        + links.join(" · ");
    break;
}
div.text = html;
"""


def _link_panel(*groups_renderers: dict[str, tuple[GlyphRenderer, int]]) -> Div:
    """A line under the chart with the links of the review selected by a click
    in any of the given renderers (the default text without a selection)."""

    sources = [
        renderer.data_source
        for groups in groups_renderers
        for renderer, _ in groups.values()
    ]
    div = Div(
        text=LINK_PANEL_DEFAULT,
        sizing_mode="stretch_width",
        styles={"font-size": "13px", "padding": "4px 8px"},
    )
    callback = CustomJS(
        args={"sources": sources, "div": div, "default_text": LINK_PANEL_DEFAULT},
        code=LINK_PANEL_CODE,
    )
    for source in sources:
        source.selected.js_on_change("indices", callback)
    return div


def _legend_items(
    *groups_renderers: dict[str, tuple[GlyphRenderer, int]],
) -> list[LegendItem]:
    """One legend item per group, with the counts of the first chart; clicking
    it hides the group in all the charts given."""

    first = groups_renderers[0]
    return [
        LegendItem(
            label=f"{LEGEND_LABELS[group]} ({count})",
            renderers=[other[group][0] for other in groups_renderers if group in other],
        )
        for group, (_, count) in first.items()
    ]


def _legend(plot: figure, items: list[LegendItem]) -> None:
    legend = Legend(
        title=LEGEND_TITLE,
        orientation="horizontal",
        ncols=2,
        click_policy="hide",
        location="center",
        label_text_font_size="9pt",
        title_text_font_size="9pt",
    )
    legend.items = items
    plot.add_layout(legend, "above")


def _mark_eras(plot: figure, first_review: date, *, labels: bool) -> None:
    """Dashed lines between the eras, their names at the bottom, on two
    alternating heights so that they don't run into each other (Tom leaving
    as an event along its line)."""

    starts = [first_review, *(era.end for era in ERAS[:-1])]
    for i, (start, era) in enumerate(zip(starts, ERAS, strict=True)):
        assert start is not None
        when = datetime.combine(start, datetime.min.time())
        if era is not ERAS[0]:
            plot.add_layout(
                Span(
                    location=when,
                    dimension="height",
                    line_color=ERA_COLOUR,
                    line_dash="dashed",
                    line_width=1.5,
                )
            )
        if not labels:
            continue
        if era.chart_label:
            plot.add_layout(
                Label(
                    x=when,
                    y=4,
                    y_units="screen",
                    x_offset=-4,
                    text=era.chart_label,
                    angle=math.pi / 2,
                    text_font_size="9pt",
                    text_color=ERA_COLOUR,
                    text_baseline="bottom",
                )
            )
        else:
            plot.add_layout(
                Label(
                    x=when,
                    y=4 if i % 2 else 20,
                    y_units="screen",
                    x_offset=4,
                    text=era.name,
                    text_font_size="8pt",
                    text_color=ERA_COLOUR,
                    background_fill_color="white",
                    background_fill_alpha=0.6,
                )
            )


def _effect_axis(plot: figure) -> None:
    plot.yaxis.ticker = FixedTicker(ticks=EFFECT_TICKS)
    plot.yaxis.formatter = CustomJSTickFormatter(code=EFFECT_FORMATTER_CODE)
    plot.yaxis.axis_label = "SU&SD effect (relative to the predicted new ratings)"
    plot.add_layout(
        Span(location=1, dimension="width", line_color="grey", line_width=1)
    )


def trend_chart(reviews: pl.DataFrame, rolling: pl.DataFrame):
    """The effect of every review in the summaries over time, and below it the
    rolling shares of reviews with significantly more and fewer ratings."""

    summary = reviews.filter("in_summary")
    first_review = summary["review_date"].min()
    assert isinstance(first_review, date)

    effects = _figure(
        title="The SU&SD effect over time",
        height=480,
        x_axis_type="datetime",
        y_axis_type="log",
    )
    groups = _scatter_reviews(effects, summary, "review_time", "effect_ratio")
    _mark_eras(effects, first_review, labels=True)
    _effect_axis(effects)
    _legend(effects, _legend_items(groups))

    shares = _figure(
        height=260,
        x_axis_type="datetime",
        x_range=effects.x_range,
        y_range=(0, 1),
    )
    months = rolling["month"].cast(pl.Datetime("ms")).to_numpy()
    lines: list[DataRenderer] = []
    for name, (label, colour) in zip(
        ("above", "below"), list(SIGNIFICANCE_COLOURS.items())[:2], strict=True
    ):
        source = ColumnDataSource(
            {
                "month": months,
                "share": rolling[f"share_{name}"].to_numpy(),
                "low": rolling[f"{name}_low"].to_numpy(),
                "high": rolling[f"{name}_high"].to_numpy(),
                "reviews": rolling["reviews"].to_numpy(),
                "series": [label] * len(rolling),
            }
        )
        shares.varea(
            x="month",
            y1="low",
            y2="high",
            source=source,
            fill_color=colour,
            fill_alpha=0.15,
        )
        lines.append(
            shares.line(
                x="month", y="share", source=source, line_color=colour, line_width=3
            )
        )
    shares.add_layout(
        Span(
            location=SIGNIFICANCE_LEVEL,
            dimension="width",
            line_color="black",
            line_dash="dashed",
            line_width=1,
        )
    )
    shares.add_tools(
        HoverTool(
            renderers=lines,
            mode="vline",
            formatters={"@month": "datetime"},
            tooltips=[
                ("Month", "@month{%B %Y}"),
                # Labels are plain text, only the values fill in fields
                (
                    "Share",
                    "@series: @share{0%} (95% interval @low{0%} to @high{0%})",
                ),
                ("Reviews in the window", "@reviews"),
            ],
        )
    )
    _mark_eras(shares, first_review, labels=False)
    shares.yaxis.formatter = NumeralTickFormatter(format="0%")
    shares.yaxis.axis_label = f"Share of reviews ({ROLLING_WINDOW_MONTHS}-month window)"
    shares.add_layout(
        Label(
            x=5,
            y=SIGNIFICANCE_LEVEL,
            x_units="screen",
            y_offset=3,
            text=f"By chance alone ({SIGNIFICANCE_LEVEL:.0%})",
            text_font_size="8pt",
            text_color="black",
        )
    )
    return column(effects, _link_panel(groups), shares, sizing_mode="stretch_width")


def views_chart(reviews: pl.DataFrame):
    """The views of every review over time (the ones left out of the summaries
    as rings) and the extra ratings per 1,000 views of the reviews in the
    summaries, both with their rolling median."""

    first_review = reviews["review_date"].min()
    assert isinstance(first_review, date)
    reviews = reviews.drop_nulls("views")
    summary = reviews.filter("in_summary")

    views = _figure(
        title="Reach and influence of SU&SD reviews",
        height=420,
        x_axis_type="datetime",
        y_axis_type="log",
    )
    groups = _scatter_reviews(views, reviews, "review_time", "views", left_out=True)
    median = rolling_median(reviews, "views")
    median_line = views.line(
        x=median["month"].cast(pl.Datetime("ms")).to_numpy(),
        y=median["median"].to_numpy(),
        line_color="black",
        line_width=3,
    )
    _mark_eras(views, first_review, labels=True)
    views.yaxis.ticker = FixedTicker(
        ticks=[50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000]
    )
    views.yaxis.formatter = CustomJSTickFormatter(
        code="return tick >= 1e6 ? `${tick / 1e6}M` : `${tick / 1e3}k`;"
    )
    views.yaxis.axis_label = "YouTube views (as of December 2026)"

    ratio = _figure(height=320, x_axis_type="datetime", x_range=views.x_range)
    ratio_groups = _scatter_reviews(
        ratio, summary, "review_time", "extra_ratings_per_1000_views"
    )
    ratio_median = rolling_median(summary, "extra_ratings_per_1000_views")
    ratio_line = ratio.line(
        x=ratio_median["month"].cast(pl.Datetime("ms")).to_numpy(),
        y=ratio_median["median"].to_numpy(),
        line_color="black",
        line_width=3,
    )
    # One legend for both charts: a click hides the group (or the medians) in both
    items = _legend_items(groups, ratio_groups)
    items.append(
        LegendItem(
            label=f"Median ({VIEWS_WINDOW_MONTHS} months)",
            renderers=[median_line, ratio_line],  # type: ignore[list-item]
        )
    )
    _legend(views, items)
    ratio.add_layout(
        Span(location=0, dimension="width", line_color="grey", line_width=1)
    )
    _mark_eras(ratio, first_review, labels=False)
    ratio.yaxis.axis_label = "Extra ratings per 1,000 views"
    return column(
        views, ratio, _link_panel(groups, ratio_groups), sizing_mode="stretch_width"
    )


def factor_chart(reviews: pl.DataFrame, factor: Factor):
    """The effect of the reviews in the summaries against one factor."""

    summary = reviews.filter("in_summary").drop_nulls(factor.column)
    rho = spearmanr(summary[factor.column], summary["susd_effect_rel"]).statistic
    plot = _figure(
        title=f"{factor.title} (Spearman's ρ = {rho:+.2f})",
        height=460,
        x_axis_type="log",
        y_axis_type="log",
    )
    groups = _scatter_reviews(plot, summary, factor.column, "effect_ratio")
    _effect_axis(plot)
    plot.xaxis.ticker = FixedTicker(ticks=list(factor.ticks))
    plot.xaxis.formatter = (
        CustomJSTickFormatter(
            code="return tick >= 1e6 ? `${tick / 1e6}M` : `${tick / 1e3}k`;"
        )
        if factor.column == "views"
        else NumeralTickFormatter(format="0,0")
    )
    plot.xaxis.axis_label = factor.label
    _legend(plot, _legend_items(groups))
    return column(plot, _link_panel(groups), sizing_mode="stretch_width")


def write_charts(
    results: pl.DataFrame,
    rolling: pl.DataFrame,
    output_dir: os.PathLike,
) -> list[Path]:
    """Writes the interactive charts as JSON files to output_dir: the trend,
    the views and one per factor, named like the static ones."""

    output_dir = Path(output_dir)
    reviews = review_source_data(results)
    charts = {
        "susd_effect_trend": trend_chart(reviews, rolling),
        "susd_views": views_chart(reviews),
        **{factor.name: factor_chart(reviews, factor) for factor in FACTORS},
    }
    paths = []
    for name, chart in charts.items():
        path = output_dir / f"{name}.json"
        with path.open("w") as file:
            json.dump(json_item(chart, ID(name.replace("_", "-"))), file)
        LOGGER.info("Saved the interactive chart to <%s>", path)
        paths.append(path)
    return paths
