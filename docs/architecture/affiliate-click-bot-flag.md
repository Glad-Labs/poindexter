# Affiliate clicks: the two bot rules and what the counts mean

> Upstream of everything here: the ingest cursor must never advance past
> `now() - ingestion_lag_seconds`, or clicks still inside CF Analytics Engine's
> write→queryable delay are lost for good —
> [analytics-ingestion-lag.md](analytics-ingestion-lag.md). The page-views twin
> of this document is [page-views-bot-flag.md](page-views-bot-flag.md).

A `/go/<code>` click travels: redirect Worker → Analytics Engine dataset
`affiliate_clicks` → `SyncAffiliateClicksJob` (every 5 min) →
`affiliate_link_clicks`. Every row is kept. Two rules decide which rows are
bots, and both write `is_bot` / `bot_reason` on the row:

| Rule       | When                                | `bot_reason`                              | Sees                                                |
| ---------- | ----------------------------------- | ----------------------------------------- | --------------------------------------------------- |
| User agent | per row, at insert                  | `ua:pattern`, `ua:missing`, `ua:backfill` | a crawler that says it is one                       |
| Run        | after each insert, same transaction | `sweep:ua_distinct_codes`                 | a crawler with a browser's user agent, by its habit |

The user-agent rule is `affiliate_click_bot_ua_pattern`
(`services/jobs/sync_affiliate_clicks.py::_classify_bot`). The run rule is
`services/affiliate_click_sweep.py`, added 2026-12-23.

## Why a second rule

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

## What is still counted, and why it is not flagged

951 rows since 2026-10-01 pass both rules. By the referrer they carry:

| Referrer                                      | Rows | What it is                                                                                                                                                                  |
| --------------------------------------------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| none                                          | 459  | A direct fetch of the redirect. 92 user agents, 56 countries, all 19 links.                                                                                                 |
| `https://www.gladlabs.io` (no trailing slash) | 243  | Not a browser: an origin-only referrer always ends in `/`. 220 are one link (`audible`) fetched at about 01:05, 07:05, 13:05, 19:05 UTC from a different country each time. |
| a page of the site                            | 183  | 171 name `/referrals`, 11 name a post, 1 an archive page.                                                                                                                   |
| another `/go/...` URL                         | 37   | A redirect naming itself as the page.                                                                                                                                       |
| the apex host `gladlabs.io`                   | 28   | The apex answers every path with a 308 to `www`; it never renders a page that could hold a link.                                                                            |
| a search engine                               | 1    |                                                                                                                                                                             |

None of these is flagged by this rule, on purpose.

**No-referrer rows are not reclassified.** They look nothing like readers in
aggregate, but no single row carries evidence. A link opened from an email
client or a feed reader also arrives with no referrer. Flagging them would
trade a number that is visibly too high for one that is invisibly wrong.

**The malformed-referrer rows (243 + 37 + 28) are evidence, and still not
flagged here.** Each shape is something a browser does not send. Turning that
into a rule is a separate decision with its own `bot_reason`; until it is made
they stay in the total and out of the narrower count below.

### `from_site_page`: the narrower count

`affiliate_link_clicks_human` carries a boolean, `from_site_page`: the
referrer starts with `site_url` + `/` and is not itself a URL under
`affiliate_redirect_base_url`. It describes the referrer's shape and flags
nothing. A browser on the site does send this: the site's policy is
`strict-origin-when-cross-origin` and `/go` is same-origin, so a click carries
the full page URL. (With the Worker on a `go.` subdomain the click is
cross-origin and carries `https://www.<site>/`, which still qualifies.)

Read it as a **ceiling on reader clicks, not a count of them**:

- The 171 `/referrals` rows come from 125 user agents in 54 countries, in one
  hour as many as 10 different links from 9 different agents. A crawler that
  changes its user agent and country per request is invisible to any rule
  keyed on them.
- There is nothing to hold them against. The page-view beacon is mounted on
  post pages only, so `/referrals` has no view count. Mounting it there would
  give these clicks a denominator.
- The 11 post-referrer rows are all one link, from 10 user agents in 8
  countries.

An install with no `site_url` reads `false` on every row.

## Two surfaces

| Question                        | Reads                                 | Consumers                                                                                                             |
| ------------------------------- | ------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| What was stored, and why?       | raw `affiliate_link_clicks`           | the ingest's replay check, the run rule, the "Stored /go clicks by bot rule" panel                                    |
| How many clicks were not a bot? | `affiliate_link_clicks_human`         | `affiliate_links.clicks` (the roll-up, shown by `poindexter affiliate list`), the Cost & Analytics "Affiliate" panels |
| How many could be readers?      | the same view, `WHERE from_site_page` | the green series and the `from_site_page` column on those panels                                                      |

`affiliate_links.clicks` stays the unflagged total. It is recomputed, never
incremented, after any ingest that inserted a row **or** flagged one: the run
rule takes rows out of totals an earlier pass already counted.

## Tunables (`app_settings`)

- `affiliate_click_bot_ua_pattern` — the user-agent rule's regex.
- `affiliate_click_sweep_enabled` (`true`) — the run rule's switch.
- `affiliate_click_sweep_window_hours` (`24`).
- `affiliate_click_sweep_max_distinct_codes` (`3`) — flags MORE than this many
  different links. Keep it at or above `affiliate_max_links_per_post`.

A value that is not a whole number of at least 1 fails the job before it
fetches anything, with the key in the message. A cap of 0 would flag every
click.

## Notes

- The run rule runs in the insert's transaction. If it fails, the inserted
  rows roll back with it and the cursor stays where it was, so the next run
  fetches and judges the same rows. A separate best-effort step would have
  left them counted as people with nothing to re-read them.
- Flagging is monotonic. To reopen after raising the cap:
  `UPDATE affiliate_link_clicks SET is_bot = false, bot_reason = NULL WHERE
bot_reason = 'sweep:ua_distinct_codes'`, then let the next ingest run or
  call `sweep_affiliate_click_bots(conn, since=None, ...)`. A row the
  user-agent rule flagged is never relabelled by the run rule.
- History was swept once by migration `20261223_063702`, which imports the
  same statement the job runs. Lowering the cap later does not re-read
  history on its own; rerun the sweep with `since=None`.
- Bot rows are kept, not deleted. `GoogleOther` (a declared Google crawler)
  does not match the default user-agent pattern; the run rule catches most of
  its rows, and adding `googleother` to the pattern catches the rest.
- Tests: `tests/integration_db/test_affiliate_click_sweep.py` (real Postgres).
