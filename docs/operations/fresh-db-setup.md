# Test a fresh database

**Last verified:** 2026-12-26, by running every step below.

This checks that an empty Postgres can become a working Poindexter database. Run
it after changing `services/migrations/`, the settings seeds, or
`poindexter setup`.

It is a test, not an install. To install Poindexter, follow the
[README quick start](../../README.md#quick-start). To rebuild a lost system from
a backup, follow [disaster-recovery.md](disaster-recovery.md).

Everything here uses its own container, its own port and its own home folder, so
it is safe on a machine that already runs Poindexter. Run it from the repo root
with the backend installed (`npm run setup`).

## 1. Start an empty Postgres

```bash
docker run -d --name poindexter-fresh \
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres \
    -e POSTGRES_DB=poindexter_brain \
    -p 127.0.0.1:15999:5432 pgvector/pgvector:pg16
```

```bash
until docker exec poindexter-fresh pg_isready -U postgres -d poindexter_brain; do sleep 1; done
```

The image must include pgvector. The plain `postgres` image fails on the first
migration with `extension "vector" does not exist`.

## 2. Run the setup wizard with a throwaway home

`poindexter setup` writes `~/.poindexter/bootstrap.toml`, so give it a different
`HOME`. **Without that it would write to your real config.**

```bash
export FRESH_HOME="$(mktemp -d)"
```

```bash
(cd src/cofounder_agent && HOME="$FRESH_HOME" poetry run python -m poindexter setup \
    --db-url postgres://postgres:postgres@localhost:15999/poindexter_brain)
```

You should see four steps finish:

```
1/4 — testing database connection…
OK — PostgreSQL 16.16 …
2/4 — applying migrations…
OK — applied 124 migration(s) (124 total) + seeded 1655 default(s)
3/4 — writing …/.poindexter/bootstrap.toml…
4/4 — provisioning initial OAuth client…
Setup complete.
```

The counts grow over time. What matters is that "applied" equals "total". A
failed migration stops the run and names the file.

## 3. Look at the result

```bash
docker exec poindexter-fresh psql -U postgres -d poindexter_brain -c \
  "SELECT (SELECT count(*) FROM schema_migrations) AS migrations,
          (SELECT count(*) FROM app_settings)      AS settings,
          (SELECT count(*) FROM qa_gates)          AS qa_gates,
          (SELECT count(*) FROM niches)            AS niches,
          (SELECT count(*) FROM oauth_clients)     AS oauth_clients,
          (SELECT count(*) FROM information_schema.tables
            WHERE table_schema = 'public')         AS tables;"
```

On 2026-12-26 this gave 124 migrations, 2,332 settings, 23 QA gates, 2 niches,
1 OAuth client and 127 tables. A migration count that differs from the number of
files means one was skipped:

```bash
find src/cofounder_agent/poindexter/services/migrations -maxdepth 1 -name '[0-9]*.py' | wc -l
```

## 4. Check both install orders

`poindexter setup` runs the migrations first. A Docker install starts the brain
first, which seeds some settings before any migration. The two orders must end
with the same database. CI checks that on every pull request
(`.github/workflows/migrations-smoke.yml`), and
[migrations.md](migrations.md#4-run-the-smoke-test-locally) has the commands.

This walkthrough does not start the worker. The whole install, up to a finished
draft, is tested every week by `.github/workflows/quickstart-e2e.yml`.

## 5. Clean up

```bash
docker rm -f poindexter-fresh
```

```bash
rm -r "$FRESH_HOME"
```

## If a step fails

| What you see                          | Why, and what to do                                                                                          |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `Connection failed: …`                | Postgres is still starting, or the port is taken. Repeat the wait in step 1, or pick another port.           |
| `extension "vector" does not exist`   | Wrong image. Use `pgvector/pgvector:pg16` or `pg17`.                                                         |
| `bootstrap.toml already exists`       | `HOME` was not set, so it found your real config. Stop, and set `HOME="$FRESH_HOME"`. Do not pass `--force`. |
| `Could not provision OAuth client: …` | The `mcp` package is missing. Run `npm run setup` again.                                                     |
| A migration fails                     | The run stops there. Fix that file; see [migrations.md](migrations.md).                                      |
