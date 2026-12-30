# Handler: `retention.ttl_prune`

Generic TTL-based row deleter. Drops rows from `row.table_name` where `row.age_column` is older than `row.ttl_days` days. Optional `row.filter_sql` narrows the scope so the same table can host multiple policies (e.g. embeddings partitioned by `source_table`).

## Row configuration

```
name:                stable slug, e.g. "embeddings.ttl_prune.audit", "page_views"
handler_name:        ttl_prune
table_name:          target PostgreSQL table
filter_sql:          optional WHERE fragment (null = no extra filtering)
age_column:          timestamp column to compare against (default: created_at)
ttl_days:            delete rows older than this many days
enabled:             whether the scheduled run (every 6 hours) includes it
config.batch_size:   optional (default 10000) — per-batch DELETE LIMIT
config.dry_run:      optional (default false) — count only, no delete
```

## Safety

- **Batched deletes** prevent long exclusive locks on large tables. The handler loops with `ctid`-keyed `DELETE` statements until a batch returns fewer rows than `batch_size`.
- **Identifier validation** rejects anything non-alphanumeric in `table_name` / `age_column` at runtime. String interpolation is used to build SQL (asyncpg can't parameterize identifiers), but a malformed seed migration can't slip SQL injection through.
- **Dry run** gives a count-only preview before enabling. `poindexter retention run NAME --dry-run` writes nothing, takes a disabled policy, and reports the count as `would_delete`. A policy whose handler has no dry run (`embeddings_collapse`) is listed as not run.

## Operator runbook

### Checking a policy before you change it

```
# 1. Count what it would delete, without deleting
poindexter retention run page_views --dry-run

# 2. Run it now
poindexter retention run page_views

# 3. Grafana -> Integrations & Admin -> Retention policies shows
#    last_run_deleted
```

### Creating a new policy

```sql
INSERT INTO retention_policies
  (name, handler_name, table_name, filter_sql, age_column, ttl_days, enabled, metadata)
VALUES (
  'my_new_policy',
  'ttl_prune',
  'some_table',
  NULL,                -- or "column = 'value'"
  'created_at',
  60,
  FALSE,
  jsonb_build_object('description', 'Why this policy exists')
);
```

Then:

```
poindexter retention run my_new_policy --dry-run
poindexter retention enable my_new_policy
```

### Seeded policies

A fresh install seeds about 20 `ttl_prune` policies, all **enabled**. They cover logs and history tables, with windows from 2 days (`live_activity`) to a year (`cost_logs`, `atom_runs`). List yours, with their windows and last runs:

```
poindexter retention list
```

Three share the `embeddings` table and skip summary rows: `embeddings.ttl_prune.audit` (90 days), `embeddings.ttl_prune.claude_sessions` (180) and `embeddings.ttl_prune.brain` (365).

### Disabling

```
poindexter retention disable my_policy
```

## Related

- Framework overview: [Integrations](/docs/integrations/index)
- Database schema reference: `docs/architecture/database-schema.md`
- Sibling handlers: `retention.downsample`, `retention.summarize_to_table`
- GH-110 (retention framework issue)
- GH-106 (original embeddings retention issue)
