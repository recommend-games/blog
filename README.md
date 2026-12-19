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

The build needs network access: it downloads the theme's libraries,
BokehJS, YouTube thumbnails and the BGG plays image, so that the pages
load nothing from other sites (see No third-party requests). Hugo keeps
the downloads in its cache directory, so later local builds reuse them.

## CI and deployment

GitLab CI runs only branch pipelines (no separate merge request pipelines,
so nothing runs twice):

- `build` builds every branch twice: `public/` is the site,
  `public-scan/` the same site with links to `http://localhost:8000/`
  for the privacy check.
- `privacy` serves `public-scan/` in the Website Evidence Collector's
  container and runs `scripts/wec_check.sh` on a fixed list of pages (see
  No third-party requests). It fails if a page makes a request to another
  site or sets a cookie, localStorage or a tracking beacon. The reports
  are kept as the job's `wec-output` artifact.
- `deploy` publishes `public/` to GitLab Pages, on the default branch
  only and only after `privacy` passed. A daily schedule on the default
  branch republishes the site so that posts with a future date go live,
  and so that the BGG plays image on the About page stays current; a
  failing privacy check stops that too.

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
- `layouts/shortcodes/youtube.html` replaces Hugo's built-in `youtube`
  shortcode but copies nothing from it. It shows a poster (the thumbnail,
  fetched at build time) with a play button, linking to the video on
  YouTube; `assets/js/youtube.js` swaps in the player on a plain click.
  Arguments: `id`, `title` (the video's title, for the play button's label
  and the player), `max-width`, `start` and `end`. It still reads Hugo's
  `privacy.youtube` settings: `privacyEnhanced` (on in `hugo.yaml`) plays
  from youtube-nocookie.com, `disable` leaves videos out.
- `bokeh-js` (`{{< bokeh-js "3.8.2" >}}`, before a post's first `bokeh`
  chart) serves the four BokehJS files of that version from the site. Each
  post keeps the version its chart JSON was made with.
- `bgg-plays` shows a BGG user's recent-plays image, fetched at build time
  and refreshed by the daily build. If BGG refuses the request, a link to
  the user's BGG profile stands in.
- `layouts/list.html`, `layouts/_partials/nav.html` and
  `layouts/_partials/header.html` are copies of the theme's files of the
  same names, changed for the site's own look (see below).
- `layouts/taxonomy.html` is a copy of the theme's index of tags and
  categories, changed so that categories show their own titles in the
  legend's order. Tags are listed as in the theme.
- `layouts/baseof.html` is a copy of the theme's page skeleton, changed
  only to open `<head>` with `layouts/_partials/ap/security-meta.html`
  (see No third-party requests).
- Those five copies were taken from Beautiful Hugo v5.3.0, as their header
  comments say; a theme update must carry the theme's changes to them over
  (see Updating Hugo and the theme).
- `layouts/_partials/after_content.html`,
  `layouts/_partials/head_custom.html` and
  `layouts/_partials/scripts_custom.html` fill hooks that the theme leaves
  empty. The first adds the "Powered by BGG" credit to posts with
  `bgg_data: true`, inlining the logo so that dark mode can turn its
  lettering light; the second preloads the fonts; the third loads the
  site's own scripts before `</body>`, each only on the pages that need it
  (`youtube.js` on pages with a video).

## No third-party requests

The Donations page promises no tracking, so a page loads nothing from
another site before the reader clicks something:

- `selfHosted: true` in `hugo.yaml` makes the theme fetch Bootstrap,
  highlight.js, PhotoSwipe, KaTeX and Fuse.js at build time (checked against
  the hashes in the theme's `data/beautifulhugo/vendor.toml`) and serve
  Font Awesome from its own `static/`. The theme's MathJax option always
  loads from a CDN, so keep KaTeX for maths.
- Bokeh charts, YouTube videos and the BGG plays image go through the
  `bokeh-js`, `youtube` and `bgg-plays` shortcodes above. Don't paste
  `<script src>`, `<iframe>` or `<img>` tags that point to other sites.
- `layouts/_partials/ap/security-meta.html` sets a Content-Security-Policy
  and a referrer policy in `<meta>` tags (GitLab Pages doesn't let a
  project set response headers). The browser then refuses anything from
  another site, apart from the YouTube player after a click, so a slip
  shows up as a broken page and in the console. Pages with the `bokeh-js`
  shortcode also allow `eval`, which BokehJS needs to draw its axes. Links
  to other sites send no `Referer`. A new kind of embed needs its host
  added to the policy.

To check a build, list the other sites its pages load from; the list
should be empty. `--minify` drops the quotes around attribute values, so
the pattern takes them as optional:

```bash
hugo --minify
grep -rhoE "<(script|link|iframe|img|source|video)[^>]* (src|href)=[\"']?(https?:)?//[^\"'/ >]+" \
  --include='*.html' public | sed -E "s/.*=[\"']?//" |
  grep -v '^https://analysisparalysis\.games' | sort | uniq -c
```

The check only sees the HTML. Watch the network tab of the browser's
developer tools too: nothing should leave the site before a click on a
video.

To check the live site, [Webbkoll](https://webbkoll.5july.net/) and
[Blacklight](https://themarkup.org/blacklight) scan a page online. The
EDPS's [Website Evidence
Collector](https://code.europa.eu/EDPS/website-evidence-collector) (WEC)
runs the same kind of scan locally, in a headless Chrome, and records
every host, cookie, localStorage entry and tracking beacon. It needs Node
24.22.1 or later. The package is in the project's own registry, not on
npmjs.org, and npm blocks the install script that downloads WEC's Chrome,
so install it in two steps:

```bash
npm install --global @EDPS/website-evidence-collector \
  --@EDPS:registry=https://code.europa.eu/api/v4/projects/812/packages/npm/
node "$(npm root --global)/@EDPS/website-evidence-collector/node_modules/puppeteer/install.mjs"
```

WEC writes its report (HTML, PDF, DOCX, JSON, a HAR of all requests and a
browser profile, about 50 MB) to `./output`, so point `-o` outside the
repository. `-l` adds a page to the scan, `-m <n>` adds n pages picked
from the links:

```bash
website-evidence-collector https://analysisparalysis.games/ -o ~/wec-output --overwrite \
  -l https://analysisparalysis.games/page/about/ \
  -l https://analysisparalysis.games/posts/susd-effect-2/ \
  -l https://analysisparalysis.games/posts/spiel-des-jahres-2026-predictions-part-2/
```

In `~/wec-output/inspection.json`, `hosts.requests.thirdParty`,
`hosts.cookies`, `hosts.localStorage` and `beacons` should all be empty.
`hosts.links.thirdParty` only lists sites the pages link to. WEC clicks
nothing, so it never sees the YouTube player.

`scripts/wec_check.sh`, which the `privacy` CI job runs, does the same
for a local build, one page at a time, and checks those fields. Build for
localhost first, or the pages' links point at the live site:

```bash
hugo --minify --baseURL http://localhost:8000/ --destination public-scan
scripts/wec_check.sh public-scan ~/wec-output
```

A page that loads something new (a new shortcode, embed or Bokeh
version) belongs in the script's list of pages.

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

The site copies some of the theme's templates and restyles the rest, so an
update can break the look while the build still passes and the HTML barely
changes. Work through every step below; `<old>` and `<new>` are the pinned
and the candidate theme tags.

1. Read the [Hugo release notes](https://github.com/gohugoio/hugo/releases)
   and the theme's commits since the pinned tag. Look for deprecations and
   template changes, above all in the files listed in steps 2 to 5.
2. **Templates copied from the theme.** See what the theme changed in its
   own versions of the five copies, and carry over every change that still
   applies; then update the version in their header comments:

   ```bash
   git -C themes/beautifulhugo diff <old> <new> -- \
     layouts/baseof.html layouts/list.html layouts/taxonomy.html \
     layouts/_partials/nav.html layouts/_partials/header.html
   ```

   For the three hooks (`after_content.html`, `head_custom.html`,
   `scripts_custom.html`), check that the theme still calls them
   (`grep -rn 'after_content\|head_custom\|scripts_custom'
   themes/beautifulhugo/layouts`). Without `scripts_custom.html`, a click
   on a video opens YouTube instead of playing in the page.
3. **Hugo's templates.** `layouts/_default/rss.xml` is Hugo's embedded
   RSS template with `.Summary` replaced by `.Content` in `<description>`.
   Compare it with the embedded template of the new Hugo version (in
   Hugo's repository under `tpl/tplimpl/embedded/templates/`) and carry
   over the changes, keeping `.Content`. The `youtube` shortcode replaces
   Hugo's but copies nothing from it, so there is nothing to carry over;
   check the release notes for changes to the `privacy.youtube` settings it
   reads.
4. **Styles.** `assets/css/custom.css` builds on the theme's CSS, and no
   build checks that. Diff the theme's styles and front-end libraries
   (`git -C themes/beautifulhugo diff <old> <new> -- assets/css
   data/beautifulhugo/vendor.toml`) and check what `custom.css` relies on:
   - the theme's `--bh-*` and `--dark-*` variables, which the "Theme
     variables" section of `custom.css` sets;
   - the theme's class names: `.navbar-custom`, `.post-preview`,
     `.post-pager`, `.blog-tags`, `ul.share`, `.footer-links`, `.toc-panel`
     and others;
   - the dark-mode link rule `[data-theme="dark"] p a` in the theme's
     `dark.css`, which `custom.css` beats with `p.`-prefixed selectors;
   - Bootstrap 5.3 and Font Awesome 7 as loaded by the theme
     (`vendor.toml`): `--bs-*` variables, `--fa-inverse` and the
     `fa-stack` markup of the footer icons, which the BoardGameGeek icon
     (`.ap-icon-bgg`) imitates;
   - workarounds for theme bugs, each explained by a comment in
     `custom.css`: the body fixed at 100vh, the navbar shrinking on scroll,
     the post pager shown on wide screens and the 404 page's padding. Drop
     a workaround once the theme fixes the bug.
5. **Theme settings and data.** The footer's icons, links and order come
   from the theme's registry `data/beautifulhugo/social.toml`, keyed by
   `Params.author` in `hugo.yaml`; BoardGameGeek is a `custom` entry.
   `webFonts: false` keeps the theme from loading Google Fonts, and
   `selfHosted: true` serves the libraries in `vendor.toml` from the site:
   check that the new version still self-hosts every library the site
   uses. The share
   buttons are hard-coded in the theme's `share-links.html` and still show
   Twitter's old bird: check whether the update changes that.
6. Build the current pin and the candidate from clean checkouts, each in the
   official image (`ghcr.io/gohugoio/hugo:<version>`).
7. Compare the outputs: the set of generated paths, `index.xml`,
   `sitemap.xml`, `<img>`/`<video>` counts and a normalised diff of the
   HTML. Resized images are renamed whenever Hugo's processing hash
   changes, which is expected. Review every remaining difference. Run the
   check in No third-party requests on the candidate's build: it must list
   no other site.
8. Run `hugo --logLevel info` and check for deprecation notices.
9. **Look at the site** in light mode, dark mode and at phone width
   (390 px), next to the current live site:
   - the home page and `/page/2/` (cards, legend, hero card on page 1
     only);
   - a category page and `/categories/`;
   - a post with tables and award pawns (e.g. the Game Designer Hall of
     Fame), a post with Bokeh charts (e.g. SUSD effect 2), a Spiel des
     Jahres predictions post full of box covers, and a World Cup post with
     the bracket animation;
   - a post with YouTube videos (e.g. the Spiel des Jahres 2026
     predictions, part 2): the posters, and a click that plays the video;
   - the About page with the BGG plays image;
   - a post's header (category, avatar), its end (BGG credit, categories,
     tags, share buttons, pager) and the footer;
   - the 404 page.

   Look for colours or fonts falling back to the theme's, plates around
   images that shouldn't have one (or missing where `plate=true`), a navbar
   that stops sticking, and anything wider than the screen.
10. Bump the image tag in `.gitlab-ci.yml`, the theme submodule and the
    table above in one merge request. Check the branch pipeline before
    merging.

The [RH blog](https://gitlab.com/mshepherd/riemannhypothesis.blog) shares
the Hugo and theme pins with this site but not its templates and styles:
steps 1 and 6 to 10 apply there, steps 2 to 5 only to what it overrides
itself.

## Troubleshooting

- An image shows blank under `hugo server` but fine in a `hugo` build:
  `hugo server` reuses processed images already in `public/`, including
  empty ones left by an interrupted run, and `--ignoreCache` doesn't touch
  them. Delete `public/` (it is build output) and restart the server.
