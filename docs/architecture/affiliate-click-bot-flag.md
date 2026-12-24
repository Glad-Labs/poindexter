# Affiliate clicks: the three bot rules and what the counts mean

> Upstream of everything here: the ingest cursor must never advance past
> `now() - ingestion_lag_seconds`, or clicks still inside CF Analytics Engine's
> write→queryable delay are lost for good —
> [analytics-ingestion-lag.md](analytics-ingestion-lag.md). The page-views twin
> of this document is [page-views-bot-flag.md](page-views-bot-flag.md).

A `/go/<code>` click travels: redirect Worker → Analytics Engine dataset
`affiliate_clicks` → `SyncAffiliateClicksJob` (every 5 min) →
`affiliate_link_clicks`. Every row is kept. Three rules decide which rows are
bots, and each writes `is_bot` / `bot_reason` on the row:

| Rule       | When                                | `bot_reason`                                                      | Sees                                                |
| ---------- | ----------------------------------- | ----------------------------------------------------------------- | --------------------------------------------------- |
| User agent | per row, at insert                  | `ua:pattern`, `ua:missing`, `ua:backfill`                         | a crawler that says it is one                       |
| Referrer   | after each insert, same transaction | `referrer:no_path`, `referrer:redirect_url`, `referrer:blocklist` | a client naming a "page" that cannot hold a link    |
| Run        | after each insert, same transaction | `sweep:ua_distinct_codes`                                         | a crawler with a browser's user agent, by its habit |

The user-agent rule is `affiliate_click_bot_ua_pattern`
(`services/jobs/sync_affiliate_clicks.py::_classify_bot`). The run rule is
`services/affiliate_click_sweep.py` and the referrer rule is
`services/affiliate_click_referrer_rule.py`, both added 2026-12-23. A row keeps
the first reason it is given; the referrer rule runs before the run rule, so a
row both would flag records the row-level evidence.

## Why the user agent is not enough

Measured on prod 2026-12-23, rows since 2026-10-01: the user-agent rule had
passed 1,960 clicks as people. All 19 links were clicked every day. The site
had about 10 human page views a day.

One row cannot show what is wrong with that. A run can. A post carries at most
`affiliate_max_links_per_post` (3) links, so a reader has little reason to
follow more than three different links in a day. A crawler that renders the
referrals page follows every one: 399 of those rows sat in hours where one
user agent followed all 19.

## The run rule

One **(user agent, country)** that follows more than
`affiliate_click_sweep_max_distinct_codes` different codes inside
`affiliate_click_sweep_window_hours` has the rows of that window flagged.

Precisely: a row is flagged when some window of that length, ending at one of
its group's clicks, holds more than the cap. It is the click-side twin of the
page-views path sweep (`sweep:ua_distinct_paths`), with three deliberate
differences.

**Grouped by user agent and country, not user agent alone.** A user-agent
string is not an identity: the current Chrome on Windows is most readers.
Country is the only other thing the Worker records. On the same data, grouping
by user agent alone flags 189 more rows (1,198 against 1,009), 168 of them
with no referrer, and takes one more of the 11 clicks that name a post as
their source. Readers are the scarce thing in this table, so the narrower
group won.

**Windows end at a click, not at `now()`.** The verdict is a function of the
rows. An ingest catching up after an outage, and the all-history backfill,
reach the same answer the five-minute job would have. After an ingest the job
passes its own lower bound as `since`, because a stored row can only join a
run when a newer click of its group arrives.

**Flagged rows keep counting.** The page-views sweep counts unflagged rows
only, so a crawler starts from zero after each flag. Here every row of the
group in the window counts, and a crawler that returns for one more link
inside the window is still the crawler.

### How the numbers were chosen

Rows flagged out of the 1,960, by window and cap, grouped by user agent +
country:

| Window | more than 2 | more than 3 | more than 4 | more than 5 | more than 7 |
| ------ | ----------- | ----------- | ----------- | ----------- | ----------- |
| 1 h    | 931         | 887         | 866         | 836         | 770         |
| 6 h    | 1,012       | 970         | 944         | 903         | 827         |
| 24 h   | 1,071       | **1,009**   | 980         | 939         | 856         |

- **Cap 3** is not tuned to the table. It is the most links one post can
  carry, so a reader of one post cannot exceed it. Every row the step from 5
  down to 3 adds (70 at 24 h) has no referrer.
- **Window 24 h** matches `beacon_flood_window_hours`. A 1 h window misses 122
  rows from crawlers that take a few links an hour.

Over all history the rule flags 1,374 of 3,054 rows. For the last 14 days it
takes the daily count the panels showed from 614 to 202 in total (2026-12-20:
125 to 10).

## The referrer rule

The run rule left 951 rows since 2026-10-01. By the referrer they carried:

| Referrer                                      | Rows | What it is                                                                                                                                                                  |
| --------------------------------------------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| none                                          | 459  | A direct fetch of the redirect. 92 user agents, 56 countries, all 19 links.                                                                                                 |
| `https://www.gladlabs.io` (no trailing slash) | 243  | Not a browser: an origin-only referrer always ends in `/`. 220 are one link (`audible`) fetched at about 01:05, 07:05, 13:05, 19:05 UTC from a different country each time. |
| a page of the site                            | 183  | 171 name `/referrals`, 11 name a post, 1 an archive page.                                                                                                                   |
| another `/go/...` URL                         | 37   | A redirect naming itself as the page.                                                                                                                                       |
| the apex host `gladlabs.io`                   | 28   | The apex answers every path with a 308 to `www`; it never renders a page that could hold a link.                                                                            |
| a search engine                               | 1    |                                                                                                                                                                             |

Three of those rows name a "page" that cannot have held a link. Each is
evidence carried by the row itself, so each is flagged:

| Shape                                  | `bot_reason`            | Derived from                                             |
| -------------------------------------- | ----------------------- | -------------------------------------------------------- |
| this site's own origin with no path    | `referrer:no_path`      | `site_url`                                               |
| a redirect URL                         | `referrer:redirect_url` | `site_url` + `affiliate_redirect_base_url`               |
| a host the operator says never renders | `referrer:blocklist`    | `affiliate_click_bot_referrer_hosts` (empty until named) |

The first two hold on any install and need no tuning. The third is a list
because whether a second host renders pages is a fact about one install: on
Glad Labs it holds the apex. The host match is exact, and `www.` is **not**
stripped (the page-views `beacon_bot_referrer_hosts` strips it): the point of
listing the apex is that it is not `www`.

What the rule deliberately does not read:

- **A click with no referrer.** The 459 look nothing like readers in
  aggregate, but no single row carries evidence, and a link opened from an
  email client or a feed reader arrives the same way. Flagging them would
  trade a number that is visibly too high for one that is invisibly wrong.
- **Another site's bare origin.** Only this site's own is measured. What
  another site's app puts in the header is not ours to judge.

Unlike the run rule it reads **every unflagged row** on each ingest that
stores anything, not just the new ones. It is one cheap pass, and it is what
makes a host listed today apply to the rows that prompted listing it. No
migration backfilled it: on Glad Labs the first ingests after the deploy, and
after the apex was listed, flagged about 430 rows of history (310 of them
since 2026-10-01).

### `from_site_page`: the narrower count

`affiliate_link_clicks_human` carries a boolean, `from_site_page`: the
referrer starts with `site_url` + `/` and is not itself a URL under
`affiliate_redirect_base_url`. It describes the referrer's shape and flags
nothing. After the three rules, 647 rows since 2026-10-01 are unflagged: 463
with no referrer, 183 from a site page, 1 from a search engine. A browser on
the site does send a site-page referrer: the site's policy is
`strict-origin-when-cross-origin` and `/go` is same-origin, so a click carries
the full page URL. (With the Worker on a `go.` subdomain the click is
cross-origin and carries `https://www.<site>/`, which still qualifies.)

Read it as a **ceiling on reader clicks, not a count of them**:

- The 171 `/referrals` rows come from 125 user agents in 54 countries, in one
  hour as many as 10 different links from 9 different agents. A crawler that
  changes its user agent and country per request is invisible to any rule
  keyed on them.
- Until 2026-12-24 there was nothing to hold them against: the page-view beacon
  was mounted on post pages only. It is on `/referrals` now, and the
  "/referrals: page views vs clicks" panel sets the two side by side. Read it
  for the steady pattern, not one day:
  - **Clicks with no views** — the client asked for the link without the
    page's script reporting a view. That is a crawler that does not run it, or
    a reader whose content blocker stops it.
  - **Views and clicks together** — consistent with readers, not proof of
    them: a headless browser runs the script too. One view can lead to several
    clicks.
- The 11 post-referrer rows are all one link, from 10 user agents in 8
  countries.

An install with no `site_url` reads `false` on every row.

## Two surfaces

| Question                        | Reads                                 | Consumers                                                                                                             |
| ------------------------------- | ------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| What was stored, and why?       | raw `affiliate_link_clicks`           | the ingest's replay check, the referrer and run rules, the "Stored /go clicks by bot rule" panel                      |
| How many clicks were not a bot? | `affiliate_link_clicks_human`         | `affiliate_links.clicks` (the roll-up, shown by `poindexter affiliate list`), the Cost & Analytics "Affiliate" panels |
| How many could be readers?      | the same view, `WHERE from_site_page` | the green series and the `from_site_page` column on those panels                                                      |

`affiliate_links.clicks` stays the unflagged total. It is recomputed, never
incremented, after any ingest that inserted a row **or** flagged one: the
referrer and run rules take rows out of totals an earlier pass already
counted.

## Tunables (`app_settings`)

- `affiliate_click_bot_ua_pattern` — the user-agent rule's regex.
- `affiliate_click_sweep_enabled` (`true`) — the run rule's switch.
- `affiliate_click_sweep_window_hours` (`24`).
- `affiliate_click_sweep_max_distinct_codes` (`3`) — flags MORE than this many
  different links. Keep it at or above `affiliate_max_links_per_post`.
- `affiliate_click_referrer_rule_enabled` (`true`) — the referrer rule's
  switch.
- `affiliate_click_bot_referrer_hosts` (empty) — comma-separated hosts that
  never render a page (`gladlabs.io`; a pasted URL is reduced to its host).
  Name a host only after reading its rows.

For the sweep settings, a value that is not a whole number of at least 1 fails the job before it
fetches anything, with the key in the message. A cap of 0 would flag every
click.

## Notes

- The run rule runs in the insert's transaction. If it fails, the inserted
  rows roll back with it and the cursor stays where it was, so the next run
  fetches and judges the same rows. A separate best-effort step would have
  left them counted as people with nothing to re-read them.
- Flagging is monotonic, and a row keeps the first reason it was given. To
  reopen one rule's rows (after raising the cap, or removing a host):

  ```sql
  UPDATE affiliate_link_clicks SET is_bot = false, bot_reason = NULL
  WHERE bot_reason = 'sweep:ua_distinct_codes';  -- or 'referrer:blocklist'
  ```

  The referrer rule re-reads them on the next ingest that stores a click. The
  run rule needs `sweep_affiliate_click_bots(conn, since=None, ...)`.

- History was swept once by migration `20261223_063702`, which imports the
  same statement the job runs. Lowering the cap later does not re-read
  history on its own; rerun the sweep with `since=None`.
- Bot rows are kept, not deleted. `GoogleOther` (a declared Google crawler)
  does not match the default user-agent pattern; the run rule catches most of
  its rows, and adding `googleother` to the pattern catches the rest.
- Tests, on real Postgres: `tests/integration_db/test_affiliate_click_sweep.py`
  and `tests/integration_db/test_affiliate_click_referrer_rule.py`; the
  settings-to-arguments helpers in
  `tests/unit/services/test_affiliate_click_referrer_rule.py`.
