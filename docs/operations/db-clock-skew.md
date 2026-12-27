# The database clock is wrong

Every row the database writes carries its own clock's time. If that clock is off, every timestamp is off with it, and nothing fails loudly. This page is for the `db_clock_skew` alert.

## How you'll notice

- **The alert:** "DB clock skew: postgres is +14400s off real time". It goes to Telegram.
- Grafana panels are empty for "last 1 hour" while the pipeline is clearly working. Rows stamped in the future fall outside the window.
- Times in the database disagree with the logs by a constant amount.

The history is on the System Health dashboard, panel **DB clock skew (seconds)**.

## Confirm it

This compares the database's clock with an outside clock:

```bash
pg=$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tAc "select extract(epoch from clock_timestamp())::bigint")
ref=$(date -ud "$(curl -sI https://www.cloudflare.com | grep -i '^date:' | cut -d' ' -f2-)" +%s)
echo "off by $((pg - ref)) seconds"
```

Up to 3 seconds is normal. Containers share the clock of the machine they run on, so the machine's clock is what's wrong, not Postgres. Restarting the database doesn't help.

## Fix it on Linux

```bash
timedatectl
```

You want `System clock synchronized: yes` and `NTP service: active`.

- **NTP is inactive:** `sudo timedatectl set-ntp true`.
- **NTP is active but not synchronized:** the time server can't be reached. Restart the service the machine uses, `sudo systemctl restart chrony` or `sudo systemctl restart systemd-timesyncd`, then look again after a minute. If it stays that way, check that the network lets out UDP port 123.
- **The clock is wrong after every power-off:** the battery on the motherboard is probably flat. NTP corrects the time after each boot, but anything written before that is stamped wrong.

A clock that is far off may be corrected slowly rather than at once. With chrony, `sudo chronyc makestep` corrects it immediately.

## Fix it on Windows (Docker Desktop)

Docker Desktop runs containers in a small Linux machine (WSL2) with its own clock. After the PC sleeps, that clock can jump by exactly your offset from UTC, for example 4 hours in New York in summer. It usually corrects itself within minutes.

1. Wait a few minutes and check again.
2. If it stays wrong, restart that machine. This stops every container:

   ```powershell
   wsl --shutdown
   ```

   Then start Docker Desktop and the stack again.

3. If it keeps happening, run `wsl --update`, and turn off sleep on a PC that should always be on.

## Rows written while it was wrong

They keep their wrong time. Most are logs and measurements and can be left alone. Check scheduled posts by hand: a clock that ran ahead may have published something early.

```bash
poindexter schedule list
```

## How the check works

`poindexter/brain/clock_skew_probe.py` runs with every brain cycle, about every 5 minutes. It compares the database's clock with the `Date:` header of a website. It can't use its own clock, because the brain shares it with the database. If the website can't be reached, it records `unknown` and doesn't alert.

It alerts once when the clock goes wrong, and again every `clock_skew_renotify_minutes` while it stays wrong.

| Setting                            | Default                      | What it does                                 |
| ---------------------------------- | ---------------------------- | -------------------------------------------- |
| `clock_skew_probe_enabled`         | `true`                       | Turns the check on or off                    |
| `clock_skew_reference_url`         | `https://www.cloudflare.com` | The website whose clock is trusted           |
| `clock_skew_threshold_seconds`     | `120`                        | How far off is too far                       |
| `clock_skew_severity`              | `critical`                   | `critical` goes to Telegram                  |
| `clock_skew_renotify_minutes`      | `60`                         | How long until it reminds you                |
| `clock_skew_sample_retention_days` | `30`                         | How long measurements are kept for the panel |
