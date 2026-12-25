# Handler: `tap.builtin_topic_source`

Runs one topic source for one niche and adds what it finds to `topic_pool`.

## What it does

1. Looks up the source named in `row.tap_type` and the niche in `row.niche_id`. A row without a niche, or naming an unknown source, raises.
2. Calls the source with its `plugin.topic_source.<name>` settings, then the row's own `config` on top, then the niche's details.
3. Drops topics the niche already covered recently, titles with no real content, and topics that are about this site itself.
4. Inserts the rest into `topic_pool`. A later batch sweep ranks the pool and turns the best into tasks; this handler creates none.

## Row configuration

```
name:            operator-chosen slug, usually == tap_type
handler_name:    builtin_topic_source
tap_type:        name of a registered topic source, e.g. hackernews, devto,
                 rss, web_search, knowledge, search_autocomplete,
                 internal_rag (`taps create` lists them all)
niche_id:        the niche the topics are for (required)
target_table:    topic_pool
schedule:        how often to fire, "every N minutes|hours|days" (the walk
                 is hourly, so anything shorter runs hourly)
config:          per-source options for this row; they override the
                 plugin.topic_source.<name> settings
enabled:         false until operator flips on
```

## Seeded rows

None. A fresh install has no topic-source row, so nothing is ingested until you
add one per niche. (Migration `20260907_202228` adds `search_autocomplete` and
`gsc_query_gap` rows, but only to a niche that already had a `hackernews` tap
when it ran.)

## Operator runbook

### Adding a source to a niche

Each tap row runs one source for one niche. Add one from the CLI:

```bash
poindexter taps create glad-labs_rss_example --type rss --niche glad-labs \
  --config '{"feed_url": "https://example.com/feed"}' --schedule "every 6 hours"
```

Before writing anything, `taps create` checks that `--type` is a registered
topic source (the name `tap.builtin_topic_source` dispatches on), that the niche
exists, and that the name is new. A mistake is refused with the list of valid
choices, instead of failing on the tap's first run. `--disabled` creates it
switched off. To change an existing tap use `taps set-config`,
`taps set-schedule`, `enable` or `disable`. `taps delete NAME --yes` removes the row and its run history.

If you write a new `services/topic_sources/*.py` plugin, register it under
`plugins.topic_source`; it is then a valid `--type`. A `plugin.topic_source.<name>`
row only permits the source. Nothing ingests until a tap row like the one above
exists.

Test it straight away with `poindexter taps run <name>`, which ignores the
schedule; `poindexter taps list` shows the last run and how many topics it added.

### Changing how often it runs

```
poindexter taps set-schedule glad-labs_rss_example "every 1 hour"
```

The runner walks the taps once an hour and runs each row whose schedule has
elapsed. A run that fails, or is declined because the GPU is busy, is retried on
the next walk instead of waiting out the schedule. Setting
`tap_interval_enforcement_enabled` to `false` runs every tap on every walk.

### Disabling

```
poindexter taps disable glad-labs_rss_example
```

Immediately effective — no restart.

## Related

- Framework overview: [Integrations](/docs/integrations/index)
- Sibling handler: [`tap.singer_subprocess`](/docs/integrations/tap_singer_subprocess) for external Singer taps
- Handler: `services/integrations/handlers/tap_builtin_topic_source.py`
- GH-103 (external taps issue)
