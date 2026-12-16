---
title: "Creative differences, same Shut Up & Sit Down effect"
subtitle: "Measuring the SU&SD effect, part 2: 206 reviews, four line-ups, one shrinking audience"
slug: susd-effect-2
share_img: /posts/susd-effect-2/susd_effect_trend.png
author: Markus Shepherd
type: post
date: 2026-12-09T01:44:20+02:00
categories:
  - BGG data
tags:
  - Shut Up & Sit Down
  - SU&SD
  - Synthetic Control
  - YouTube
  - John Company
  - Tom Brewster
  - Matt Lees
  - Quintin Smith
bgg_data: true
---

<script type="text/javascript" src="https://cdn.bokeh.org/bokeh/release/bokeh-3.10.2.min.js" ></script>
<script type="text/javascript" src="https://cdn.bokeh.org/bokeh/release/bokeh-widgets-3.10.2.min.js" ></script>
<script type="text/javascript" src="https://cdn.bokeh.org/bokeh/release/bokeh-tables-3.10.2.min.js" ></script>
<script type="text/javascript" src="https://cdn.bokeh.org/bokeh/release/bokeh-api-3.10.2.min.js" ></script>

At the end of September, Tom Brewster left [Shut Up & Sit Down](https://www.shutupandsitdown.com/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/) (SU&SD). Nobody outside the company knew until this month, when he [announced his new channel](https://boardgamewire.com/index.php/2026/12/02/tom-brewster-leaves-shut-up-sit-down-after-disagreement-over-business-direction-unveils-new-channel-trusty-store/) [🗄️](https://web.archive.org/web/20261209/https://boardgamewire.com/index.php/2026/12/02/tom-brewster-leaves-shut-up-sit-down-after-disagreement-over-business-direction-unveils-new-channel-trusty-store/), Trusty Store, and explained why he'd left: he had disagreed with the direction of the business while being publicly responsible for it, and being editor "did not afford much control". Matt Lees [replied on the SU&SD website](https://www.shutupandsitdown.com/update-regarding-toms-departure/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/update-regarding-toms-departure/), disputing that Tom had lacked control and adding that, for a long time, Tom had made it clear that the style of videos Matt was making was "actively detracting from his vision for the future of the channel".

Who's right about what happened behind closed doors, I can't judge – and I'm not trying to. But two of the people who've made SU&SD what it is over the past few years have told us, in their own words, that they wanted to make rather different things – the kind of "creative differences" that are usually just a polite phrase in a press release, spelled out in public. Which makes me wonder: if the people behind the channel have been pulling in different directions for a while, would we be able to see it in the channel's influence?

Over here at [Recommend.Games](https://recommend.games/#/), we've got a tool for exactly that question. Back in 2024, I [measured the Shut Up & Sit Down effect]({{<ref "posts/susd_effect/index.md">}}): how many extra ratings a game gets on BoardGameGeek (BGG) because SU&SD reviewed it. That article looked at the 2023 reviews only. So, much like we recently [brought the Designer Hall of Fame up to date]({{<ref "posts/designer_hall_of_fame_2/index.md">}}), let's revisit the SU&SD effect – this time with every review since 2017, and with the channel's YouTube numbers on top.


## A brief history of SU&SD

Quintin Smith ("Quinns") and Paul Dean founded SU&SD in 2011, and Matt Lees joined soon after – his first post on the website dates from 2013. Our data covers reviews from 2017 onwards, which leaves us with four line-ups:

* **Quinns, Paul & Matt** until Paul left in October 2018.
* **Quinns & Matt** until Tom joined in May 2020.
* **Quinns, Matt & Tom** until Quinns stepped back to launch [Quinns Quest](https://www.shutupandsitdown.com/shut-up-sit-down-quinns-quest-and-the-year-ahead/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/shut-up-sit-down-quinns-quest-and-the-year-ahead/) in February 2024. By then, Tom had already taken over as editor-in-chief.
* **Matt & Tom** until Tom left at the end of September 2026, about eight months after resigning as editor.

Of course, other people presented videos, too, but these are the faces of the channel. Alongside the line-ups, the business changed. Sponsored previews have been part of it since SU&SD's own convention, SHUX, began in 2017. In November 2024, SU&SD [partnered with the publisher Play to Z](https://www.shutupandsitdown.com/were-partnering-with-play-to-z-to-launch-exciting-new-games/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/were-partnering-with-play-to-z-to-launch-exciting-new-games/) on a line of games called "SU&SD Presents", and from 2025 on, more sponsored videos followed: first about a single game, along with a [post explaining their approach to sponsored content](https://www.shutupandsitdown.com/susd-tariffs-and-sponsored-content/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/susd-tariffs-and-sponsored-content/), then dozens of previews at a time in the "Board Games Direct" events.

For what it's worth, the Play to Z partnership is where I personally got off the bus. The sponsored SHUX previews I mostly ignored, and I found their partnership with the publisher CMYK a bit cringe – from the [SU&SD expansion for Monikers](https://www.shutupandsitdown.com/announcing-the-susd-expansion-for-monikers/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/announcing-the-susd-expansion-for-monikers/) to helping make [Wilmot's Warehouse](https://www.shutupandsitdown.com/videos/wilmots-warehouse/) [🗄️](https://web.archive.org/web/20261209/https://www.shutupandsitdown.com/videos/wilmots-warehouse/) – but I could live with both. I understand the financial strain, and that a channel like this needs revenue beyond what its patrons can give. But doing marketing for the companies you're meant to critique is one thing – becoming a competitor in the field instead of an outside observer is another. For me, a critic's integrity matters enough that I simply lose interest once it's compromised, however understandable the reasons. Tom's reasons for leaving seem to point in a similar direction: sponsorship, he said, raises "very reasonable concerns about the validity of all your coverage". That's not taking sides in their dispute, though – Matt, too, wrote that sponsored content is something he's "never been personally keen on"; it just bought them the breathing room to make what they care about. Since I no longer watch them myself, I'd rather let the data speak in what follows. 🤷


## John Company, revisited

The showcase of the 2024 article was Tom's review of {{% game 332686 %}}John Company{{% /game %}}, a 48-minute video essay. BoardGameWire singles out the very same video as one of Tom's standout works at SU&SD, and it's pretty much what Trusty Store promises to be all about: just a handful of "unmissable" games each year, in videos that will be "a lot longer, a lot more dense". So before we look at all the reviews, let's check in on our old friend, crunched with the updated method (more on what changed [at the end](#whats-new-in-the-method)):

{{< img src="332686_ykrqCX2_mhU_synthetic_control" plate=true alt="Number of ratings of John Company before and after the SU&SD review, compared to the synthetic control" >}}

In the 60 days after the review, the game received 385 new ratings, while its synthetic twin – the weighted mix of similar games that didn't get a review – would have received 241. That's **144 extra ratings, or 60% more** than without the video. And none of the 100 placebo games – games we pretend got the same review – had a larger effect:

{{< img src="332686_ykrqCX2_mhU_susd_effect_placebo" plate=true alt="The SU&SD effect on John Company compared to the effects on 100 placebo games" >}}

So the effect from the 2024 article holds up. Let's see if it's the same for all the others.


## The SU&SD effect over time

We ran the same analysis on 206 reviews from January 2017 to October 2026. For 151 of them, the synthetic twin tracks the game well enough before the review to measure an effect; the other 55 are left out of everything below.[^flags] Here are all 151, with the size of each dot showing how many views the video got on YouTube:

{{% bokeh src="susd_effect_trend.json" plate=true %}}

The top part shows the effect of each review. The colour tells us if the effect stands out against the placebo games: **green** means the game got significantly more ratings than nearly all the placebo games, **orange** significantly fewer, **grey** neither. The bottom part shows the share of green and orange reviews over a sliding two-year window. This is an interactive plot, as are all the others below: hover over a dot for the details of the review, click it for links to the review on YouTube and on the SU&SD website and to the game, and click an entry in the legend to hide those reviews.

Over the whole period,[^tom] the median review increased the new ratings in the following two months by **42%** (95% interval: 25% to 50%), or about 42 extra ratings. 82% of the reviews brought more ratings than predicted, and **64% significantly more** – by chance alone, we'd expect 5%. Only 7% brought significantly fewer ratings, close to what chance alone gives.

And by line-up:

| Line-up | Reviews | Median effect | 95% interval | Median extra ratings | Significantly more ratings | Significantly fewer ratings |
| :--- | ---: | ---: | :---: | ---: | ---: | ---: |
| Quinns, Paul & Matt | 23 | **+36.5%** | +11.6% to +62.1% | +40 | 65% | 9% |
| Quinns & Matt | 30 | **+63.2%** | +11.9% to +103.0% | +23 | 63% | 10% |
| Quinns, Matt & Tom | 59 | **+37.6%** | +20.0% to +49.2% | +42 | 63% | 7% |
| Matt & Tom | 38 | **+34.8%** | +18.9% to +56.2% | +46 | 63% | 5% |

The line-ups are remarkably alike: around 63% of the reviews in every line-up brought significantly more ratings. The median effect jumps around a bit, but the intervals overlap widely, and a permutation test[^permutation] finds no difference between the line-ups (p = 0.37). The two-year window does show a dip around 2022 and 2023, when only about half of the reviews stood out, but the share has climbed back to around 70% since 2024, and the intervals are wide throughout.

That includes the Matt & Tom years – the very years in which, by both their own accounts, they were pulling in different directions. **A SU&SD review moved as many ratings then as it did in the early days**, and if anything, the share of reviews that stood out rose again. But that's only half of the story.


## Reach and influence

The same can't be said about the size of the audience. Here are the YouTube views of each review over time (including the 55 left out above, as rings: the views don't depend on our model), and below them the extra ratings per 1,000 views:

{{% bokeh src="susd_views.json" plate=true %}}

The median review in the Quinns, Paul & Matt days has 266,000 views by now. The median Matt & Tom review: 127,000. **The audience per review has more than halved.** To be fair, older videos have had more time to gather views, so the decline isn't quite as steep as it looks, and with only today's view counts, we can't tell how much of it is down to that. Still, the decline is steady over the years rather than a gap between old and new, and it does tell a story.

At the same time, the extra ratings per 1,000 views have gone *up*: from 0.17 in the early days to 0.45 for Matt & Tom (with the same caveat in reverse: fewer views by now inflate the ratio of the recent videos a little).

| Line-up | Reviews | Median views | Median extra ratings per 1,000 views |
| :--- | ---: | ---: | ---: |
| Quinns, Paul & Matt | 37 | 266k | +0.17 |
| Quinns & Matt | 38 | 253k | +0.09 |
| Quinns, Matt & Tom | 84 | 167k | +0.30 |
| Matt & Tom | 46 | 127k | +0.45 |

That's the nuance I find most interesting in this whole analysis: SU&SD **reaches fewer people, but the people it still reaches listen more**.[^growth] It's what you'd expect if the casual viewers drifted off while a loyal core audience – exactly the kind of people who'd go and rate a game on BGG – stayed. Fewer people watching would usually be the very definition of waning influence. But by the measure we care about here, what happens to a game after the review, there's no sign of it.


## What makes a big SU&SD effect?

With 151 reviews, we can also go beyond single examples and ask what goes with a bigger effect.

**Small games get the biggest lift.** The fewer ratings a game had before the review, the larger the effect (Spearman's ρ = −0.44). The 2024 article could only show this with examples like {{% game 311031 %}}Five Three Five{{% /game %}} and {{% game 331571 %}}My Gold Mine{{% /game %}}; now it's clear across all reviews. Taking all factors together,[^regression] where a review brings a game twice its predicted ratings, a game with ten times as many ratings gets only 1.2 times. For an established game, a review is one more voice among many; for a hidden gem, it might be the first time most people hear about it.

{{% bokeh src="susd_effect_by_size.json" plate=true %}}

**Length doesn't matter.** Short reviews and long video essays have the same effect, give or take (ρ = −0.04). Depth might win hearts, but it doesn't win more BGG ratings than a shorter video does.

{{% bokeh src="susd_effect_by_length.json" plate=true %}}

**Views help, but less than you'd think.** On their own, views have hardly anything to do with the effect (ρ = +0.07), partly because the more watched reviews tend to be of bigger games (ρ = +0.24), which get smaller effects. Comparing games of the same size and time: where a review brings twice the predicted ratings, one with ten times the views brings about 3.6 times.

The biggest effects – among reviews with at least 100 new ratings afterwards, so we aren't just looking at tiny games – are mostly games with only a few hundred ratings or fewer before the review:

| Game | Review | New ratings | Extra ratings | SU&SD effect | Plot |
| :--- | :---: | ---: | ---: | ---: | :---: |
| {{% game 357873 %}}The Old King's Crown{{% /game %}} | 2025-10-02 | 631 | +606 | **+2489%** | [[link]](357873_H7hg92a6xQI_synthetic_control.svg) |
| {{% game 262547 %}}Don't Get Got!{{% /game %}} | 2019-11-27 | 130 | +121 | **+1505%** | [[link]](262547_9zUQklAZMa4_synthetic_control.svg) |
| {{% game 233078 %}}Twilight Imperium: Fourth Edition{{% /game %}} | 2017-11-17 | 1,251 | +1,122 | **+874%** | [[link]](233078_PLybps39ZwM_synthetic_control.svg) |
| {{% game 371183 %}}Joyride: Survival of the Fastest{{% /game %}} | 2024-11-22 | 447 | +382 | **+594%** | [[link]](371183_B3qw5EtB90c_synthetic_control.svg) |
| {{% game 401978 %}}Undaunted 2200: Callisto{{% /game %}} | 2024-09-19 | 249 | +212 | **+585%** | [[link]](401978_P6JPfeMIfzQ_synthetic_control.svg) |
| {{% game 306735 %}}Under Falling Skies{{% /game %}} | 2020-11-25 | 716 | +602 | **+532%** | [[link]](306735_tzEbm7T1UFc_synthetic_control.svg) |
| {{% game 253499 %}}A War of Whispers{{% /game %}} | 2020-01-22 | 257 | +215 | **+521%** | [[link]](253499_dYBf_BAZBH8_synthetic_control.svg) |
| {{% game 331571 %}}My Gold Mine{{% /game %}} | 2023-07-19 | 182 | +141 | **+346%** | [[link]](331571_RpwG12caMoU_synthetic_control.svg) |
| {{% game 182694 %}}Watson & Holmes{{% /game %}} | 2017-03-10 | 152 | +113 | **+299%** | [[link]](182694_6P9NZCSiS7w_synthetic_control.svg) |
| {{% game 332800 %}}Summoner Wars (Second Edition){{% /game %}} | 2021-06-02 | 188 | +124 | **+194%** | [[link]](332800_o9Trlf3x8I0_synthetic_control.svg) |

The record holder is {{% game 357873 %}}The Old King's Crown{{% /game %}}: a game that had been quietly collecting a handful of ratings a week, until the review hit and it got about 26 times as many new ratings as predicted. {{% game 233078 %}}Twilight Imperium: Fourth Edition{{% /game %}} is a different case: hardly an unknown franchise, but the game had only just come out, with 238 ratings at the time of the review. When a review coincides with a release like that, not all of the uplift is necessarily down to SU&SD.

{{< img src="357873_H7hg92a6xQI_synthetic_control" plate=true alt="Number of ratings of The Old King's Crown before and after the SU&SD review, compared to the synthetic control" >}}


## Conclusion: smaller audience, same influence

So, has the SU&SD effect waned? Not as far as BGG ratings are concerned: whatever the creative differences, they didn't show up in what a review does for a game. What has waned is the audience – but those who still watch seem to be the ones who matter most to a game.

It's too early to tell what Tom's departure means: only a single review in our data comes after it. But it needn't be a story with a winner and a loser. If anything, the disagreement that has now played out in public suggests that both sides can finally follow their own editorial voice, without compromising for the other, and there's no reason why SU&SD and Trusty Store couldn't both thrive.

Tom is betting on depth: a handful of long, dense videos a year, very much in the spirit of {{% game 332686 %}}John Company{{% /game %}}. Our data adds a small twist to that, as the length of a review made no difference to how many ratings it moved. But a 48-minute video essay was never really about BGG ratings anyway. Once Trusty Store has a few reviews out, we can measure their effect, too – so ask me again in two years. 🎲


## Postscriptum: the technical details

### What's new in the method

The idea is the same as in the [2024 article]({{<ref "posts/susd_effect/index.md">}}), so I'll keep this short. A few things changed, partly because we now look at hundreds of reviews instead of 22:

* We count **ratings** on BGG instead of all collection items, and take the day of the YouTube upload as the review date.
* The synthetic twin learns from the **90 days before** the review and predicts the 60 days after. The 300 games it's made of are drawn among games of a similar size *and* a similar trend before the review. Games SU&SD reviewed themselves can't be part of it, nor can games whose counts jump around for reasons that have nothing to do with popularity (merged BGG entries and the like).
* We give the effect **relative to the predicted new ratings**: +100% means twice as many new ratings as predicted.
* Reviews where the synthetic twin doesn't track the game before the review are **left out**. If the model can't get the past right, we shouldn't trust it with the future.
* Every review gets a **placebo test** against 100 other games, which gives us a p-value for each review.

Individual numbers moved quite a bit compared to the 2024 article – {{% game 351538 %}}Bamboo{{% /game %}}, for instance, went from +50% to no effect at all – while others, like {{% game 11 %}}Bohnanza{{% /game %}} at +20%, barely changed. {{% game 332686 %}}John Company{{% /game %}} went from "roughly a quarter" of all new ratings – 33% more than predicted, in today's terms – to 60% more now. That's a good reminder that a single review's number comes with a lot of uncertainty.

The overall picture, on the other hand, is very stable. Since the games that make up each synthetic twin are drawn at random, I reran everything with five other random draws. The overall median moved between +37% and +45%, and the test between the line-ups never came anywhere near significance (p between 0.10 and 0.62). The Quinns & Matt years came out on top in every run, though, at +56% to +71% – a hint, but not more than that.

As in 2024, some caveats apply: ratings on BGG are a coarse measure of interest, positive or negative, and we can't rule out that something else happened on the same day as a review.

### Data and code

You can find the results for all 206 reviews in [this CSV file](susd_effect.csv). If you want to verify the model and run the code yourself, as always you can find the complete code on [GitLab](https://gitlab.com/recommend.games/blog/-/tree/master/experiments/synthetic_control), including all the details on the data, the flags and the placebo test.


[^flags]: Mostly (48 of the 55) because the synthetic twin's count drifts too far from the game's own before the review, and 7 because the game was too new to have enough history. The CSV file lists the reason for each review.
[^tom]: Including the one review in our data after Tom left, too few for a line-up of its own.
[^permutation]: We shuffle the line-up labels between the reviews 10,000 times and check how often the medians differ at least as much as they really do.
[^growth]: BGG itself has grown, too: in the Matt & Tom years, it saw about 36% more new ratings a year than in the Quinns, Paul & Matt years. That explains part of the rise, but even adjusted for it, a view brought about twice as many extra ratings as in the early days.
[^regression]: A linear regression of the effect (on a log scale) on the number of ratings before the review, the length of the review, its views and the date. Together, they explain about 30% of the variation in the effect.
