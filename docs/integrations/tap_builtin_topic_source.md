# Handler: `tap.builtin_topic_source`

Adapter that brings the existing in-repo topic_source scrapers (hackernews, devto, web_search, knowledge, codebase) into the declarative `external_taps` model.

## What it does

Delegates to `services.topic_sources.runner.run_all()` (the same runner the scheduler already uses) and filters the summary to the source name specified in `row.tap_type`. The actual topic persistence (dedup, similarity scoring, `content_task` row creation) happens inside the existing plugin — this handler is purely a shape adapter.

## Row configuration

```
name:            operator-chosen slug, usually == tap_type
handler_name:    builtin_topic_source
tap_type:        name of the in-repo topic_source plugin
                 (hackernews | devto | web_search | knowledge | codebase)
target_table:    content_tasks  (advisory — the plugin already knows)
schedule:        how often to fire, "every N minutes|hours|days" (the walk
                 is hourly, so anything shorter runs hourly)
config:          forwarded to the plugin via the topic_sources runner's
                 PluginConfig.load path. Free-form per-source config.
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

### Why this adapter exists

The existing topic_source plugin architecture is already declarative-ish (via `plugin.topic_source.<name>` app_settings rows). This adapter just brings the enablement into one table (`external_taps`) so:

1. Grafana can show tap state alongside webhook / retention state.
2. Operator CLI is uniform (`poindexter taps …` mirrors `webhooks …` and `retention …`).
3. Future Singer-protocol taps live in the same table — one list of "what is this system ingesting from?".

## Caveats

- **Full-runner invocation:** each handler call invokes `run_all()` and filters to the tap's name. When multiple built-in taps are enabled, each fires its own `run_all()`. The existing runner is idempotent via content_hash dedup, so this is safe but slightly wasteful. Fixing this would require the topic_sources runner to accept a single-source filter — tracked as a follow-up.
- **No per-source config isolation in v1:** the old `plugin.topic_source.<name>.config` app_settings rows still drive per-source behavior. Moving that config into `external_taps.config` is a follow-up migration.

## Related

- Framework overview: [Integrations](/docs/integrations/index)
- Sibling handler: `tap.singer_subprocess` (stub — full external Singer tap support)
- Existing runner: `services/topic_sources/runner.py`
- GH-103 (external taps issue)
