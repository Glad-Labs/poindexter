# Issue auto-triage

Three layers, one rule: a label is applied only when the issue's own text
justifies it. Otherwise that field stays empty and is reported to you.

## Layers

1. **On open.** `.github/workflows/triage-on-open.yml` turns a conventional
   title prefix (`feat:`, `fix:`, `docs:`) into a type label. It runs in both
   repos.
2. **Filed findings.** A finding whose delivery is `github_issue` is filed with
   the `finding` label plus whatever `findings.<kind>.labels` lists
   (comma-separated, for example `bug,pipeline`).
3. **Weekly sweep.** Mondays at 09:40 local time, over every open issue in both
   repos.

## What the weekly sweep does

`poindexter-session@triage-sweep` is a systemd timer
([scheduled-agents.md](scheduled-agents.md)). It runs
`scripts/ops_sessions/triage_sweep.py`, which calls
`scripts/triage/run_weekly_sweep.py` and then:

- adds the **type** label the title prefix implies, and records it in
  `audit_log` as `issue_triaged`;
- adds an **area** label when the title and the first 600 characters of the body
  match the keywords of exactly one area. Two matching areas, or none, means no
  label;
- posts one Discord message listing the issues that still need a type, area or
  priority (the first 25), and a count of issues without a milestone.

It never sets a priority or a milestone. Those are yours: use
`gh issue edit <number> --repo <owner/repo> --add-label P2-medium`.

There is no on/off setting. To stop the sweep, disable the timer:

```bash
sudo systemctl disable --now poindexter-session@triage-sweep.timer
```

Preview it without changing a label:

```bash
python scripts/triage/run_weekly_sweep.py --dry-run
```

Until 2026-12-26 the session looked for field names the sweep never writes, so
every run logged `proposals=0`, added no area label and posted nothing. A
missing field now fails the run.
