# Database migrations that didn't run

The worker applies new database migrations when it starts. If new code arrives and the worker isn't restarted, the database is behind the code. Every 5 minutes the brain asks the worker whether that is so, and fixes it.

## What it does

1. **Waits for running work.** A restart would throw away a post or a video in progress. It waits up to 30 minutes for a post and up to 90 for a video, then restarts anyway.
2. **Refreshes the deploy copy**, if you turned that on. It sets `~/.poindexter/deploy/glad-labs-stack` to the exact contents of `origin/main`, so the restart can't run old or stray files.
3. **Restarts the worker**, which applies the migrations.
4. **Checks again.** If the database is up to date you hear nothing. Otherwise it tries again, waiting a little longer each time.
5. **Pages you** after 3 failed tries, once. It starts over when the number of waiting migrations changes.

You are paged at once if the restart itself fails, or if the worker doesn't come back healthy. A worker that started less than 2 minutes ago, or that is just being replaced, is left alone until the next check.

## If you get paged

The worker's log says which migration failed and why:

```bash
docker logs poindexter-worker --since 30m 2>&1 | grep -iE "migration" | tail -20
```

See what is applied and what is waiting:

```bash
poindexter migrate status
```

Usually the migration has a mistake, and restarting again won't help. Fix it in a new pull request. To see what the brain tried:

```sql
SELECT timestamp, event_type, details->>'detail'
  FROM audit_log
 WHERE source = 'brain.migration_drift_probe'
   AND event_type NOT LIKE '%\_ok'
 ORDER BY timestamp DESC
 LIMIT 20;
```

A `migration_drift_resync_failed` notice means step 2 failed. The restart still happens, but it may run old code. Check that the deploy copy is on the latest commit:

```bash
git -C ~/.poindexter/deploy/glad-labs-stack status -sb
```

## Settings

| Setting                                | Default        | Meaning                                              |
| -------------------------------------- | -------------- | ---------------------------------------------------- |
| `migration_drift_auto_recover_enabled` | `true`         | Restart the worker. When off, you are only told      |
| `migration_drift_auto_sync_enabled`    | `false`        | Refresh the deploy copy first                        |
| `migration_drift_deploy_checkout_path` | `/host-deploy` | Where the brain's container sees the deploy copy     |
| `migration_drift_recover_max_attempts` | `3`            | Tries before it pages                                |
| `migration_drift_defer_while_inflight` | `true`         | Wait for running work                                |
| `migration_drift_max_inflight_defers`  | `6`            | How many checks to wait for a post (6 × 5 minutes)   |
| `migration_drift_max_render_defers`    | `18`           | How many checks to wait for a video (18 × 5 minutes) |

## Turning on the refresh

Only turn it on if your stack runs from a separate deploy copy. The refresh **deletes every uncommitted change** in that copy, so it must be a folder nobody works in. On Linux:

1. Create the copy, and the timer that updates it every 10 minutes:

   ```bash
   bash scripts/setup-deploy-checkout.sh
   bash scripts/linux/install-deploy-sync.sh
   ```

2. Start the stack from it:

   ```bash
   bash ~/.poindexter/deploy/glad-labs-stack/scripts/start-stack.sh up -d
   ```

3. Turn it on:

   ```bash
   poindexter settings set migration_drift_auto_sync_enabled true
   ```

Normal deploys are described in [CI and deploy](ci-deploy-chain.md). This check is only the safety net for when a deploy didn't restart the worker.

## For developers

The brain's container runs as root, but the deploy copy belongs to you. Git refuses to work in someone else's folder, and if it is forced to, it leaves files behind that you can't change. So `_run_git` in `brain/migration_drift_probe.py` runs git as the owner of the folder. Use it for any new git command there.
