---
title: About
date: 2020-04-26T12:00:00+03:00
comments: false
---

## Analysis Paralysis

This blog takes the data we collect for [Recommend.Games](https://recommend.games/) and tries to answer interesting questions with them (at least we think they are interesting). Here's what you'll find:

- **Spiel des Jahres predictions:** every year since 2020, we try to predict the nominees and winners of the [Spiel des Jahres]({{<ref "posts/sdj_essay/index.md">}}) awards, and then check how we did.
- **Rankings and ratings:** how the BoardGameGeek ranking [works]({{<ref "posts/reverse_engineer_bgg/index.md">}}) and how to [debias]({{<ref "posts/debiased_rankings/index.md">}}) it, the [best year for board games]({{<ref "posts/highest_rated_year/index.md">}}) and the [Game Designer Hall of Fame]({{<ref "posts/designer_hall_of_fame/index.md">}}).
- **Elo ratings:** [how they work]({{<ref "posts/elo_1/index.md">}}), and what they predict for [board games]({{<ref "posts/elo_3/index.md">}}), [snooker]({{<ref "posts/elo_2/index.md">}}) and the [World Cup]({{<ref "posts/elo_2c/index.md">}}).
- **Curiosities:** [how long a game of High Society lasts]({{<ref "posts/high_society/index.md">}}), [how hard Orchard is]({{<ref "posts/orchard/index.md">}}) or [the Shut Up & Sit Down effect]({{<ref "posts/susd_effect/index.md">}}).

Everything we do is open source, including work in progress: the code behind the articles lives in the blog's [GitLab repository](https://gitlab.com/recommend.games/blog), so you can rerun the analyses or get a sneak peek at upcoming articles. Better yet, you can contribute by fixing typos, suggesting new topics or even performing some analyses yourself!


## Recommend.Games

[**Recommend.Games**](https://recommend.games/) strives to recommend the best board games for you, based on the user ratings from [BoardGameGeek](https://boardgamegeek.com/). Its own [About page](https://recommend.games/#/about) explains how.


## Markus Shepherd

{{< img src="markus" size="x300" alt="Markus Shepherd" style="border-radius: 50%;" >}}

My name is [Markus Shepherd](https://riemannhypothesis.blog/about/me/) (né Schepke) and I'm a mathematician 🧮 turned machine learning practitioner 👨‍🔬 and board game enthusiast 🎲 from 🇩🇪 Germany living in 🇫🇮 Finland with my wife 👩‍⚕️ and our daughters Stella ✨ and Luna 🌝.

I'm all over the internet, so if you want to get in touch, you have a choice of platforms where I will probably forget to respond. Please don't take it personally. 🤷

- <i class="ap-icon-bgg fa-fw" aria-hidden="true"></i> [BoardGameGeek](https://boardgamegeek.com/user/Markus%20Shepherd)
- <i class="fab fa-x-twitter fa-fw" aria-hidden="true"></i> [X (Twitter)](https://x.com/MarkusRShepherd)
- <i class="fab fa-bluesky fa-fw" aria-hidden="true"></i> [Bluesky](https://bsky.app/profile/markus.recommend.games)
- <i class="fab fa-mastodon fa-fw" aria-hidden="true"></i> [Mastodon](https://tabletop.social/@markus)
- <i class="fab fa-gitlab fa-fw" aria-hidden="true"></i> [GitLab](https://gitlab.com/mshepherd)
- <i class="fab fa-github fa-fw" aria-hidden="true"></i> [GitHub](https://github.com/MarkusShepherd)
- <i class="fab fa-linkedin fa-fw" aria-hidden="true"></i> [LinkedIn](https://www.linkedin.com/in/markusschepke)
- <i class="fas fa-envelope fa-fw" aria-hidden="true"></i> [Email](mailto:markus@recommend.games)

If you enjoy our work, please check out the [Donations]({{<ref "page/donations/index.md">}}) page or tell your friends about us.

{{< bgg-plays user="Markus Shepherd" alt="My recent plays on BoardGameGeek" >}}

## How I use AI

Machine learning is my day job, so it won't surprise you that AI helps with this blog, too, both as a coding agent and as a writer. How much it contributes varies a lot from one article to the next: sometimes it writes most of the code or drafts most of the text, sometimes much less, and the older articles were written before any of this existed.

What doesn't vary: the questions, the story and the conclusions are mine, nothing goes out before I've edited and approved it, and I'm responsible for every number and every word. If you find a mistake, that's on me – please let me know.

Every article since 2023 ends with a short note on how it was made. For the full picture, everything is open source: you can follow the work commit by commit in the [GitLab repository](https://gitlab.com/recommend.games/blog).

## Built with open source

Analysis Paralysis is made with free and open source software, and we're grateful to everyone behind it:

- **Site:** [Hugo](https://gohugo.io/) with the [Beautiful Hugo](https://github.com/halogenica/beautifulhugo) theme, [Bootstrap](https://getbootstrap.com/) and [Font Awesome](https://fontawesome.com/) icons.
- **Fonts:** [Archivo](https://github.com/Omnibus-Type/Archivo) and [Source Serif 4](https://github.com/adobe-fonts/source-serif), under the SIL Open Font License.
- **Analyses:** [Python](https://www.python.org/) with [polars](https://pola.rs/), [pandas](https://pandas.pydata.org/), [NumPy](https://numpy.org/) and [Jupyter](https://jupyter.org/); plots by [matplotlib](https://matplotlib.org/), interactive charts by [Bokeh](https://bokeh.org/).
- **Archived copies:** the 🗄️ links next to external links lead to the [Internet Archive](https://archive.org/)'s [Wayback Machine](https://archive.org/web/).
