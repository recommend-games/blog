# 🎲 Recommend.Games Blog 📝

Source of [Analysis Paralysis](https://analysisparalysis.games/), built with
[Hugo](https://gohugo.io/) and the
[Beautiful Hugo](https://github.com/halogenica/beautifulhugo) theme.

## Requirements

| Tool               | Version   | Pinned in                          |
| ------------------ | --------- | ---------------------------------- |
| Hugo (standard)    | 0.172.3   | `.gitlab-ci.yml` (`default.image`) |
| Beautiful Hugo     | v5.3.0    | `themes/beautifulhugo` submodule   |
| uv                 | 0.13.15   | `.gitlab-ci.yml` (`UV_VERSION`)    |
| Python (via uv)    | 3.13      | `.gitlab-ci.yml` (`UV_PYTHON`)     |
| PyYAML (via uv)    | 6.0.4     | `sync_assets.py.lock`              |

Use the same Hugo version locally (`hugo version`). CI fails on any build
warning (`--panicOnWarning`), so check a local build for warnings before
pushing.

## Building from a clean checkout

```bash
git clone --recurse-submodules https://gitlab.com/recommend.games/blog.git
cd blog
# or, in an existing clone:
git submodule update --init --recursive

uv run --locked sync_assets.py  # copy generated assets into content/posts
hugo server                     # preview on http://localhost:1313/
hugo --minify                   # production build into public/
```

`sync_assets.py` copies the files listed in `asset-links.yaml` (mostly plots
and CSVs from `experiments/`) into their post bundles and regenerates
`content/posts/.gitignore` so the copies are not committed. Every mapped
source is required: the script exits non-zero if any is missing. Re-run it
whenever an experiment's output changes. Without it, the `img` and `animation`
shortcodes fail the build with the name of the missing resource.

## CI and deployment

GitLab CI runs only branch pipelines (no separate merge request pipelines,
so nothing runs twice):

- `test` builds every branch other than the default branch.
- `deploy` builds the default branch and publishes `public/` to GitLab
  Pages. A daily schedule on the default branch republishes the site so
  that posts with a future date go live.

## Custom templates

- `layouts/_default/rss.xml` is Hugo's embedded RSS template with
  `.Summary` replaced by `.Content`, so feeds carry full posts. Keep this
  override until Hugo or the theme offer full-content feeds.
- `layouts/shortcodes/` holds the site's own shortcodes (`img`,
  `animation`, `game`, `sdj`, …). `animation` plays a video inline like a
  GIF (autoplay, loop, muted, no controls) and matches `src` without its
  extension; the theme's own `video` shortcode shows controls and needs the
  exact file name. Don't give a shortcode a name the theme already uses:
  `hugo server` then mixes up the two when the file changes.
- `layouts/list.html`, `layouts/_partials/nav.html` and
  `layouts/_partials/header.html` replace the theme's files of the same
  names for the site's own look (see below).
- `layouts/taxonomy.html` replaces the theme's index of tags and
  categories, so that categories show their own titles in the legend's
  order. Tags are listed as in the theme.
- `layouts/_partials/after_content.html` adds the "Powered by BGG" credit
  to posts with `bgg_data: true`, inlining the logo so that dark mode can
  turn its lettering light.

## Look and feel

The site keeps the theme's structure and scripts but has its own look:

- `assets/css/custom.css` holds all the styles: the fonts, the colours for
  light and dark mode (mapped onto the theme's `--bh-*` and `--dark-*`
  variables), and the rules for the navbar, home page, post cards, post
  body, tables and footer. The theme loads it after its own CSS.
- The fonts, Archivo for headings and Source Serif 4 for text, are
  self-hosted in `static/fonts/` next to their SIL Open Font License texts.
  `webFonts: false` in `hugo.yaml` stops the theme from loading its Google
  Fonts, and `layouts/_partials/head_custom.html` preloads the two main
  files.
- Every post names one category in its front matter
  (`categories: [BGG data]`). Each category has a page,
  `content/categories/<name>/_index.md`, with its exact title, the colour
  of its cube and its place in the home page legend (`weight`); a new
  category needs one. The legend and the post headers link to these pages.
- Images, videos and Bokeh charts stand on their own. Plots and
  screenshots get `plate=true` on the `img`, `animation` or `bokeh` shortcode
  (`{{% bokeh src="x.json" plate=true %}}`), which puts them on a white plate
  (dimmed in dark mode); box covers, photos, logos and animations don't.
- The award shortcodes (`sdj`, `kdj`, `kindersdj`) print the name in bold
  after a pawn in the award's colour. Use them for every mention of an
  award rather than colouring text by hand.
- The byline of a post by the site's author shows the avatar set in
  `Params.author.avatar` (an image in the About page's bundle).
- `layouts/_partials/nav.html` is a sticky bar with the logo and the title.
  `layouts/_partials/header.html` renders the home masthead and the headers
  of posts, pages and lists.
- `layouts/list.html` shows the home page, sections and tag pages as a grid
  of cards (`layouts/_partials/ap/card.html`), the first one wide. A card's
  picture is the post's `share_img`, resized by
  `layouts/_partials/ap/card-image.html`.

## Updating Hugo and the theme

This procedure also applies to the
[RH blog](https://gitlab.com/mshepherd/riemannhypothesis.blog), which shares
the same baseline.

1. Read the [Hugo release notes](https://github.com/gohugoio/hugo/releases)
   and the theme's commits since the pinned tag. Look for deprecations and
   template changes, above all in the files the site replaces (see Custom
   templates) and in the theme's CSS variables.
2. Build the current pin and the candidate from clean checkouts, each in the
   official image (`ghcr.io/gohugoio/hugo:<version>`).
3. Compare the outputs: the set of generated paths, `index.xml`,
   `sitemap.xml`, `<img>`/`<video>` counts and a normalised diff of the
   HTML. Resized images are renamed whenever Hugo's processing hash
   changes, which is expected. Review every remaining difference.
4. Run `hugo --logLevel info` and check for deprecation notices.
5. Bump the image tag in `.gitlab-ci.yml`, the theme submodule and the
   table above in one merge request. Check the branch pipeline before
   merging.
