# Handler: `retention.downsample`

Keeps recent raw rows, aggregates older rows into a coarser rollup table, then deletes the raw rows the rollup now represents. Classic time-series pattern — useful for `gpu_metrics`, `sensor_samples`, any high-frequency append-only table where you want long history but not long-at-full-fidelity history.

## Row configuration

```
name:                slug, e.g. "gpu_metrics"
handler_name:        downsample
table_name:          raw table to downsample from
age_column:          timestamp column (default: created_at; gpu_metrics uses timestamp)
downsample_rule:     JSONB — see shape below
enabled:             whether the scheduled run (every 6 hours) includes it
config.dry_run:      optional (default false)
```

### `downsample_rule` JSONB shape

```json
{
  "keep_raw_days": 30,
  "rollup_table": "gpu_metrics_hourly",
  "rollup_interval": "1 hour",
  "aggregations": [
    { "col": "utilization", "fn": "avg", "as": "avg_utilization" },
    { "col": "memory_used", "fn": "avg", "as": "avg_memory_used" },
    { "col": "power_draw", "fn": "max", "as": "peak_power_draw" }
  ]
}
```

Allowed aggregation functions: `avg`, `min`, `max`, `sum`, `count`. Additional functions require extending the whitelist in `services/integrations/handlers/retention_downsample.py`.

Allowed intervals: a whole number of seconds, minutes, hours, days or weeks (`"30 minutes"`, `"1 day"`), or exactly `"1 month"` or `"1 year"`.

An optional `group_by` list adds columns to the bucket. `sensor_samples` uses `["source", "metric_name"]`, one rollup row per sensor per hour.

## Precondition: rollup table must exist

The handler does **not** create the rollup table. For the two seeded policies, `gpu_metrics` and `sensor_samples`, the baseline schema already has it (`gpu_metrics_hourly`, `sensor_samples_hourly`) and both are enabled. For a new policy, create it first:

```sql
CREATE TABLE my_metrics_hourly (
    bucket_start  timestamptz PRIMARY KEY,  -- MUST be unique for ON CONFLICT
    avg_value     double precision
);
```

Column names must match the `as` names in `aggregations`. With `group_by`, the unique constraint must cover `bucket_start` and every `group_by` column.

## Operator runbook

```
poindexter retention run gpu_metrics --dry-run   # how many rows would be rolled up (would_affect)
poindexter retention run gpu_metrics             # run it now
poindexter retention show gpu_metrics            # the rule and the last run
```

### How the handler works

1. **Find the cutoff**: the start of the bucket that holds `now() - keep_raw_days`. Only whole buckets are rolled up, so the newest one waits for a later run.
2. **Count** the raw rows older than that. If there are none, stop.
3. **Insert** the aggregated buckets into `rollup_table`, skipping any already there.
4. **Delete** the same raw rows.

All of it is one transaction, so a failure leaves both tables as they were.

Until 2026-12-25 the cutoff fell inside a bucket. A run rolled up the first part of an hour, and the next run skipped that hour as already present and deleted the rest unrecorded. Hourly rows written before then can miss part of an hour at each run's boundary. The bucket was also always an hour, whatever `rollup_interval` said.

## Related

- Framework overview: [Integrations](/docs/integrations/index)
- Sibling handler: `retention.ttl_prune`
- GH-110 (retention framework issue)
