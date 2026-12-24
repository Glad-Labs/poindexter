# Self-Healing

Poindexter tries to **fix problems before it pages a human**. Every alert
should have an auto-resolution path that is exhausted first; paging is the last
resort, not the first response. This doc describes the self-heal machinery: the
brain's liveness probes, the host Recovery Agent, the detect→act→escalate loop
they form, and the rule-driven **firefighter** that generalizes that loop across
every alert on the dispatch path.

## Principle: self-heal before paging

A probe that detects a problem should, where it safely can:

1. **Attempt recovery** (restart the container, re-run the launcher, reapply the
   compose spec).
2. **Bound the attempts** with a rolling cap so a genuinely broken thing can't
   trigger a restart loop.
3. **Escalate to a page** only when recovery fails or the cap is reached.

A _successful_ self-heal is recorded in `audit_log` (and surfaces on the
Findings / System Health dashboards) but does **not** page — the whole point is
that the operator doesn't have to care about transient failures.

### Which brain notices page

Paging means Telegram. The brain daemon sends its own notices (the ones
that bypass the alert dispatcher) through two senders in `brain_daemon.py`:

- `notify` pages: Telegram **and** Discord #ops. It takes no severity, so
  anything handed to it reaches the phone.
- `notify_discord_ops` sends a Discord #ops notice and never touches
  Telegram. It resolves the webhook the same way `notify` does
  (`app_settings.discord_ops_webhook_url`, then the
  `DISCORD_OPS_WEBHOOK_URL` env var) and logs a WARNING when a notice
  reaches no one.

Both try up to `brain_notify_send_attempts` (3) times when the network drops
the message (connection errors, timeouts, HTTP 429 and 5xx), waiting
`brain_notify_retry_delay_seconds` (3, doubling) in between. An alert is sent
once and its repeats are suppressed as duplicates, so before 2026-12-24 one
dropped connection lost it for good. A critical alert that Discord took and
Telegram did not is recorded in `alert_events.dispatch_result` as
`sent: Discord only; Telegram did not accept the page`.

An outage, a probe classified `critical`/`error`, or a self-heal that
failed or could not run, pages. A self-heal that worked, a recovery, an
informational or warning heads-up, and a probe classified `warning`/`info`
(the default for any probe nobody has reconsidered) is a Discord notice.
Alerts and findings that go through the dispatcher are routed by severity
there instead (`alert_dispatcher._channels_for`; see
[findings routing](../architecture/findings-routing.md)).

| Notice                                                                                                                       | Sent by                                                                                       | Channel |
| ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- | ------- |
| `ALERT: <svc> is DOWN` / `🚨 <svc> DOWN (Nx)`                                                                                | `monitor_services`, a critical service with no usable response                                | page    |
| `⚠️ Service <svc> DEGRADED` / `✅ Service <svc> recovered from degraded`                                                     | `monitor_services`, the up-but-pressured transition and its end                               | Discord |
| `Auto-restarted <container>`                                                                                                 | `restart_service`, the restart worked                                                         | Discord |
| `Failed to restart …` / `Service <svc> is down. …` (Docker CLI missing, restart error, no container mapping, no host script) | `restart_service`, the heal failed or has no path                                             | page    |
| `🚨 <SERVICE> MAJOR OUTAGE`                                                                                                  | `monitor_external_services`, status page at major / critical                                  | page    |
| `✅ <SERVICE> recovered`                                                                                                     | `monitor_external_services`, a paged outage back to operational                               | Discord |
| `🔧 Auto-remediation: cancelled N stuck task(s) …`                                                                           | `auto_remediate`, the stuck-`in_progress` sweep                                               | Discord |
| `🔧 Auto-remediation: pipeline idle …` / `… high failure rate …`                                                             | `auto_remediate`, once per episode                                                            | Discord |
| `🚨 No metered PSU power …`                                                                                                  | PSU watchdog in `log_electricity_cost`, critical                                              | page    |
| `✅ PSU wall-power recovered` / `↗️ PSU partial recovery` / `⚠️ Shelly meter dropped …`                                      | PSU watchdog, info                                                                            | Discord |
| `🔴 Probe '<name>' failed Nx` / `⚠️ Probe '<name>' ERRORED` — probe classified `critical`/`error`                            | `health_probes.run_health_probes` (`notify_fn`)                                               | page    |
| `⚠️ Probe '<name>' failed Nx (warning)` / `⚠️ Probe '<name>' ERRORED` — probe classified `warning`/`info` (the default)      | `health_probes.run_health_probes` (`info_fn`)                                                 | Discord |
| `… failed Nx (<severity>) AND Alertmanager is unreachable …`                                                                 | `health_probes.run_health_probes`, a Prometheus-covered probe, at the probe's own severity    | either  |
| a `⚠️ Self-heal …` that failed                                                                                               | `health_probes.run_health_probes` (`notify_fn`), whatever the probe's severity                | page    |
| `✅ Probe '<name>' recovered` / a `🔧 Self-heal …` that worked                                                               | `health_probes.run_health_probes` (`info_fn`)                                                 | Discord |
| `⚠️ ALERTER APPEARS SILENT …`                                                                                                | `business_probes.probe_silent_alerter` — classified `critical` (the pager may itself be dead) | page    |
| `WEBHOOK QUIET — …`                                                                                                          | `business_probes.probe_webhook_freshness` — classified `warning`                              | Discord |
| `BROKEN POSTS — …`                                                                                                           | `post_performance_probe.probe_post_performance` — classified `warning`                        | Discord |
| `grafana_api_token has been empty …`                                                                                         | `alert_sync`, after 4, 8, 16 … empty cycles, never more than ~24 h apart                      | Discord |

**`worker_error_rate` pages a failing pipeline, and from 2026-05-16 to
2026-12-22 it could not.** It reads the `task_executor` block of the worker's
`/api/health`. The in-process executor that kept those counters was deleted in
the Prefect cutover and the endpoint went on reporting them as literal zeros,
so the probe answered "No tasks processed yet" on every run, as did
`poindexter costs` and the MCP status line. The endpoint now counts runs that
reached an outcome over `worker_error_rate_window_hours` (24) from
`pipeline_tasks` (`TasksDatabase.get_run_outcome_counts`; a QA rejection is an
outcome, not a failure), and reports "unknown" rather than zero when it cannot
read them. The probe fails when at least `worker_error_rate_min_failures` (3)
runs failed and they are more than half of those that finished. The floor is
there because no day in the 150 before had more than two failures.

**Probe severity is a small allowlist, not a full map.**
`poindexter/brain/probe_severity.py`'s `PROBE_DEFAULT_SEVERITY` names only
the probes whose failure is a genuine outage or blinds the monitoring:
`db_ping`, `ollama_models`, `worker_error_rate`, `disk_space`,
`public_site`, `gpu_temperature` and `silent_alerter`. Every other probe,
including `cadence_slo`, `approval_queue`, `pipeline_throughput`,
`webhook_freshness`, `post_performance` and any probe added later, defaults
to `warning`, a Discord notice. That is the safe direction: a probe nobody
has classified should not page.

A probe's severity decides all of its failure-side notices. A crash
follows it: the monitoring code is broken, so the check is blind, and
being blind to a warning-class signal is a warning (the rule #4051 set for
the branch-drift canary). A critical probe's crash still pages, and a
crash is never suppressed by Prometheus coverage. A Prometheus-covered
probe's own report when Alertmanager can't deliver follows it too; that
case needs delivery, not specifically Telegram. A failed self-heal pages
whatever the probe's severity, because escalating when recovery fails is
the principle this doc opens with.

One gap to know about:

- `disk_space` fires at 10% free of the brain container's root
  filesystem, about 180 GB on prod's 1.8 TB Docker disk. That is well
  ahead of Prometheus's `PoindexterDiskSpaceLow` (20 GB, warning) and
  `PoindexterDiskSpaceCritical` (10 GB, critical).

**A Prometheus-covered probe pages through its covering rule.** While
Alertmanager is healthy the brain says nothing about `db_ping`,
`ollama_models`, `embeddings_freshness` and `publish_rate`. The rules
named for each in `health_probes.PROMETHEUS_COVERING_RULES` notify instead,
and `tests/unit/brain/test_prometheus_covered_probes.py` fails if a
covering rule is gone or if a probe classified `critical`/`error` is covered
only by rules that don't page. The test exists because the two sides
disagreed for five months: `PoindexterOllamaDown` was `warning` (Discord
only) from 2026-04-19 to 2026-09-28 while `ollama_models` was `critical`, so
an unreachable Ollama never paged, while `OllamaNoModelsLoaded` ("up but
empty") did.

`PoindexterOllamaDown` is `critical` since 2026-09-28, still `for: 3m`,
with no `unless` guard. The risk in raising it was a false page: a slow
`/api/tags` zeroes `poindexter_ollama_reachable`, and on 2026-06-21 a render
did exactly that. Measured first, over Prometheus's full 15-day retention
(2026-09-13 to 09-28, one sample per 15-second scrape):

- 23 of 85,318 samples read 0: 12 isolated single samples and two short
  episodes, about a minute on 2026-09-21 and two minutes on 2026-09-26
  (during a UPS-on-battery event). The longest unbroken run was 90 s. The
  rule went pending 3 times, for 60 s at most, and never fired.
- Renders don't zero it: 1 zero in 32.5 h of `media_render`, 22 in the
  other 323 h, and 1 in the 44 h that GPU 0 ran at 80% or more. The
  2026-06-21 timeout was on the old Windows host. A GPU-busy guard would
  blind the rule during every render and filter out nothing that was
  measured.
- A zero is the worker's check failing, not Ollama. For the 8 zeros the
  host journal still covers, Ollama's access log has no request from the
  worker at that moment, and the 9,773 `/api/tags` requests it did log
  answered in under 1 ms at p99 and never took over 1 s.
- The brain doesn't cause it. All 47 RAM recycles since 2026-09-12 targeted
  `ollama-vision` (:11435), which this gauge doesn't watch, and a recycle
  unloads a runner through Ollama's API without stopping the server.
  `recover_via_agent` restarts `ollama-primary` only after three failed
  5-minute probes. In 30 days of brain logs `ollama_models` never failed
  and `ollama_embedding` failed at most twice in a row, so it never ran,
  and a unit restart takes about a second.
- `alert_events` holds 9 firings, all 2026-07-13 to 07-19 on the old
  Windows host (three alongside `PoindexterHostMemoryThrashing`), and none
  in the 71 days since, while other Prometheus alerts arrived every week.
  That stretch covers all of the Linux host's time (it took over
  2026-07-23), so at `critical` the rule would never have paged there.

Without a firefighter rule, the page goes out before the brain's own restart
of `ollama-primary` would run (3 minutes against 10 to 15), the same order as
`PoindexterWorkerDown` and the worker restart. With the `restart_host_service`
rule (see [Host services](#host-services--restart_host_service)), the
[firefighter](#deterministic-firefighter-detect--act--verify--escalate) holds
the page. It asks Ollama for `/api/tags` from the brain, and if nothing
answers it restarts `ollama-primary` through the Recovery Agent, within
about 30 s of Alertmanager's notification. It pages only if the alert hasn't
resolved 600 s later. If Ollama answers the brain, or the restart fails, it
pages at once, and the page ends with the reason.

**A covering rule has to fire in the probe's own failure condition, and no
test can check that.** `cost_freshness` deferred to
`DailySpendApproachingLimit`, `DailySpendOverBudget` and `MonthlySpendHigh`
from 2026-04-19 to 2026-09-28. The probe fails when no inference has been
cost-logged for `cost_freshness_max_age_hours` (default 24) and the
approval-queue throttle doesn't explain it. The spend rules fire on spend
level, which reads low in exactly that condition, so an inference drought,
or LLM calls that stopped reaching `cost_logs`, reached no one while
Alertmanager was up. None of the 67 alerting rules live on prod measures
`cost_logs` freshness. Grafana's "Ollama Unresponsive" overlaps only while
tasks are pending, and `ProbePipelineIdleJob` watches task creation, not
inference. So the probe is out of the map and the brain reports it itself,
as a warning (a Discord notice). Measured before lifting the suppression:

- In 30 days of brain logs (8,644 `[PROBES]` lines to 2026-09-28)
  `cost_freshness` never failed, while 12 other probes did, so the change
  adds no notice at current behaviour.
- Over 90 days of `cost_logs`, the longest inference gap with the brain
  running was 10.0 h (2026-08-16). Every longer gap had the brain silent for
  all but minutes of it: host or stack outages, including the only two over
  24 h (73.8 h from 2026-07-20, 47.5 h from 2026-08-04). A brain that is down
  reports nothing either way.

The probe's expected-idle check reads the throttle's own limit now. A
drought while the approval queue is full is back-pressure, and "full" was a
hardcoded 3 while `pipeline_throttle.is_queue_full` reads
`max_approval_queue` (5 on prod, 100 by default), so on prod 3 or 4 waiting
tasks turned a real drought into "pipeline throttled". The probe reads
`max_approval_queue` with the throttle's fallback and its 0-means-off rule,
and `test_brain_health_probes.py` runs the throttle and the probe on the
same values.

The mix-up also ran the other way. Gitea #238 copied that approval-queue
check onto `DailySpendApproachingLimit` and `DailySpendOverBudget` as
`unless poindexter_approval_queue_length > 0`, which muted both whenever a
task awaited approval: 72% of the 15 days to 2026-09-28. On 2026-07-14, the
one day total spend crossed the $4 warning line ($4.11 from 22:33 UTC), at
least three tasks were waiting and no alert arrived. Both rules fire on
spend alone since 2026-09-28.

Every probe is tunable through one JSON setting,
`app_settings.brain_probe_severity_overrides` (for example
`{"worker_error_rate": "warning", "cadence_slo": "critical"}`), read each
brain cycle, so changing a probe's channel needs no redeploy.

Two failure modes this table exists to prevent, both seen on prod in the 30
days to 2026-09-25:

- **Notices that paged.** Every Discord row above except the degraded and
  PSU notes used to go through `notify`. The "pipeline idle" line was
  re-sent every 5-minute cycle while the state held and reached Telegram 41
  times. Successful self-heals and probe recoveries paged too. `auto_remediate` now announces a lasting state (idle, high
  failure rate) once, when it starts, and again only after it has ended and
  come back. The state is held in memory, so a brain restart mid-episode
  costs one repeat notice. A **third** case of the same failure mode
  surfaced the same day: a probe _failure_ had no severity either, so a
  business/quality signal — `cadence_slo` (missed cadence target),
  `pipeline_throughput` (7-day dip), `approval_queue` (backlog) — paged
  exactly like a database outage. 20 such pages in the 30 days to
  2026-09-25 and none was an outage; all 20 are Discord notices now.
  `business_probes.py` and
  `post_performance_probe.py` had the identical shape:
  `post_performance` paged 120 times and `webhook_freshness` 31 times, for
  business/SEO signals, never outages. 111 and 31 of those came within 15
  minutes of a brain restart. Both kept their "daily" schedule in a
  module-level `_last_run` dict that every restart emptied, so each
  restart re-sent the same finding (fixed; see
  [Probe schedules survive a restart](#probe-schedules-survive-a-restart)).
  For `post_performance` that was the whole broken-post list: one post
  until 2026-09-04, then 78 growing to 129.
- **Notices that went nowhere.** `send_discord(msg)` with no `webhook_url`
  resolves the public lab-logs channel (`discord_lab_logs_webhook_url`), not
  #ops, and prod does not configure it. The degraded notices and the PSU
  info notes went through that path. All 16 degraded notices and their 16
  recovery notices were dropped, while this doc said they reached Discord.
  Any PSU note would have been dropped too; they aren't logged, so none
  were counted. A Discord-only notice must go through
  `notify_discord_ops`. The one deliberate lab-logs sender is the operator
  digest.

## Deterministic firefighter (detect → act → verify → escalate)

The probes below are the _original_ self-heal: each one hard-codes its own
recovery for the surface it watches, on the 5-minute cycle. The **firefighter**
is the generalization — a rule-driven `detect → act → verify → escalate` loop
that runs on the **alert-dispatch path** (the brain's 30-second
`alert_dispatcher.poll_and_dispatch`), so _any_ alert can earn an auto-recovery
without a bespoke probe. It lives in `poindexter/brain/remediation/` (`registry.py` /
`rules.py` / `engine.py`) and is wired into the dispatcher.

The loop, when an alert is about to page:

1. **Detect.** The dispatcher holds an `alert_events` row it's about to send:
   the first row of a dedup run, or the first row of a new episode inside one
   (see [Episodes](#episodes--one-look-per-recurrence-not-per-dedup-window)).
2. **Match.** `engine.evaluate_for_dispatch` looks up a `remediation_rules` row
   for the alert (exact `alertname` first, then `match_regex` over
   alertname/fingerprint). A matched rule acts deterministically. **No rule →
   the alert pages as usual**: a first sighting is never persistent, so the
   LLM long-tail declines it. The long-tail gets its one look later, on the
   repeat where the alert turns persistent (Plan B, below).
3. **Act.** The matched rule names an action in the **action registry** (below).
   The engine runs it, writes a `remediation_action` row to `audit_log`, and — if
   the action ran OK — **holds the page**. The `alert_events` row is marked
   `remediating: <action> (run <id>)` instead of sent.
4. **Verify.** On a later poll cycle (once the grace, `verify_after_seconds`,
   has elapsed), `engine.run_verify_scan` asks _did it work?_ It reads the
   alert's own rows in `alert_events`, found by the fingerprint the producer
   stamped on the row the firefighter acted on. What counts as a fix depends on
   who produced the alert (see [the verify](#the-verify--what-counts-as-a-fix)).
   Fixed → **resolved, silently** (`remediation_verify` row, `result=resolved`,
   no page). Not fixed → **still firing → page now** (`result=still_firing`),
   on the channels the alert's own page would have reached (see
   [Safety guardrails](#safety-guardrails)). Either way the row records the
   `evidence` it went on.
5. **Escalate.** An action that couldn't even run pages immediately — there's
   nothing to wait for. A tripped circuit breaker or rate cap pages as usual —
   the firefighter steps aside rather than hammering a broken thing.

Everything rides existing tables — no new state store. `remediation_rules` holds
the rules; `audit_log` (`event_type IN ('remediation_action','remediation_verify')`)
is both the durable history and the circuit-breaker's memory; `alert_events` is
the "still firing?" oracle.

### The verify — what counts as a fix

Two kinds of producer write `alert_events`, and silence after an action means
opposite things from each:

| Producer                                                                       | How it reports                                                                                                                                                    | Fixed                                                                                   | Not fixed                                                                                                                | Grace when the rule sets none                                                                                                                                          |
| ------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A probe: the container health watch, most brain probes, findings               | Re-fires every cycle while the problem lasts.                                                                                                                     | No firing row since the action (`no_refire`).                                           | A firing row at the alert's severity since the action (`refired`), even if a recovery row follows: the fix did not hold. | `ops_firefighter_verify_after_seconds` (120). An LLM pick waits longer when the alert re-fires slowly: `ops_firefighter_llm_verify_intervals` of its re-fire interval. |
| Alertmanager, and Grafana alerting (both post to `/api/webhooks/alertmanager`) | Sends a firing notification once per episode, repeats it only every `repeat_interval` (4 h for Alertmanager, 1 h for Grafana), and a resolved one when it clears. | Its latest notification since the row acted on is `resolved` (`resolved_notification`). | Its latest is `firing`, because the alert came back (`refired`), or it has sent nothing (`no_resolved_notification`).    | `ops_firefighter_alertmanager_verify_after_seconds` (600)                                                                                                              |

Only a firing row is ever a re-fire. Alertmanager's resolved notification
carries the firing row's fingerprint and severity, so it shares the dedup key.

The engine tells the two apart by `starts_at` (`engine.verify_signal_for`). A
notifier reports when the alert's episode began: every notification of one
episode carries the same `starts_at`, and it is never the moment the row was
written. A probe either leaves `starts_at` out or stamps `NOW()` in the same
insert, which makes it equal to `received_at`. On prod that splits the table
exactly along the webhook (2026-09-25: 1,810 webhook rows, 9,541 probe and
findings rows, no exceptions). `starts_at` being set is not enough on its own:
eight brain probes stamp it, among them `docker_port_forward_restart_skipped`,
which re-fires every five minutes. A probe that one day writes a real episode
start would be read as a notifier. Its verify would then wait for a resolved
row and page without one, a loud failure rather than a blind one.

**Why this changed (glad-labs-stack#4023).** Until 2026-09-25 the verify read
`alert_dedup_state.last_seen_at`, which the dispatcher moves on every row of the
alert's dedup key. That works for a probe. For Alertmanager it was blind both
ways. A failed restart of Pyroscope or Promtail read as resolved: nothing
re-fires inside the 120 s grace, since Alertmanager repeats every 4 h. The 4 h
repeat then landed outside the 120-minute dedup window, started a new run, and
was restarted and "resolved" again. That cycle repeated every four hours and
never paged. The other way round, the resolved notification moves
`last_seen_at` too, so any grace long enough to see it read a fix that worked as
still firing. An action recorded without the producer's fingerprint (before the
change, or an alert whose row has none) is still judged that way, with evidence
`dedup_state`.

**Sizing the grace for an Alertmanager rule.** A resolved notification lands at
the notifier's first `group_interval` tick after the alert clears (5 min for
both notifiers here), so a grace shorter than that pages every fix as still
firing. A target that comes back up and dies again re-fires once the rule's
`for:` has elapsed, at the tick after that. Cover `for:` + `group_interval` and
the verify sees the relapse. A shorter grace isn't silent: the relapse is
restarted as a new episode and the circuit breaker bounds it, but the operator
hears later. The 600 s default covers PyroscopeDown (`for: 5m`) and PromtailDown
(`for: 3m`). `test_the_alertmanager_grace_covers_a_resolved_notification_and_a_relapse`
reads the notifier configs and those two rules and fails if either outgrows
it. For a rule on an alert with a longer `for:`, pass `--verify-after`.

The page for a fix that did not hold says which evidence it went on, for
example
`[FIREFIGHTER] auto-remediation did not resolve PyroscopeDown: attempted restart_container, still firing after 600s (no resolved notification since the action)`.
PyroscopeDown is a warning, so that page goes to Discord only (see
[Safety guardrails](#safety-guardrails)).

### Episodes — one look per recurrence, not per dedup window

The dispatcher's dedup run collapses every repeat of a fingerprint for paging.
A run lasts until the alert has been quiet for
`alert_repeat_suppress_window_minutes` (120 on prod). A probe that re-fires every
cycle keeps pushing `last_seen_at` forward, so its run lasts as long as the
problem, plus two hours. Until 2026-09-25 the firefighter saw only the first row
of a run. An alert that came back inside the window after a successful fix was
just a suppressed repeat. It was never remediated, and it paged only through
the run's one AI summary, or not at all if that summary had already gone out.

Now the firefighter sees the first row of every **episode**. A firing row inside
a run starts a new episode when the previous one demonstrably ended since the
fingerprint's last remediation attempt (`_detect_new_episode` in
`alert_dispatcher.py`):

| Boundary            | When                                                                                                                                                                                                           | Paging                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Verified fix**    | The fingerprint's latest `remediation_action` has a `remediation_verify` with `result=resolved`, written during this run.                                                                                      | The dedup run restarts at this row. The firefighter acts and the page is held. Or it declines, and the row pages like a first fire. The page says the alert came back after a verified fix, and why it was not remediated this time.                                                                                                                                                                                                        |
| **Source resolved** | The producer wrote a `status='resolved'` row for the alert (same stored fingerprint) after the last attempt, or after the run began if there was none. This row is the first firing row of its key since then. | Offered to the firefighter like a first sighting. If it acts, the page is held. If it declines, dedup decides as before (suppressed, or the run's summary), and the row records why. The operator has already been paged in this run: every way into this case goes through a failed verify, a failed action, or a first fire the firefighter did not hold (a run that a resolved row started restarts at its first firing row, see below). |

Around the two boundaries:

- A **pending** attempt (acted, not yet verified) is never a boundary. A
  re-fire then means the fix did not hold, and the verify pages.
- Repeats inside an episode stay suppressed and are not offered again.
- A `resolved` row never opens an episode. Since 2026-09-25 it also never
  escalates to the run's AI summary. Alertmanager's resolved notification shares
  the firing row's dedup key, so past the 30-minute threshold it used to page
  "Repeating alert — fired N times" with nothing saying the alert had resolved.
  That was 50 pages in the 90 days before the change, 8 of them critical.
- A run that a `resolved` row **started** restarts at its first firing row.
  Alertmanager re-sends a still-firing alert only every 4 h, so its resolved
  notification can land after the window closed on the last firing one. It then
  starts a run and pages `[RESOLVED …]`. The next firing notification used to be
  a suppressed repeat of that run: the operator was told the alert resolved and
  heard nothing when it came back (glad-labs-stack#4024). Since 2026-09-25 it is
  a first fire: it pages, and the firefighter sees it. Replaying the 90 days of
  prod `alert_events`, 26 recurrences page as `[FIRING …]`. Of those, 17 had been
  silent and 9 had been folded into a "Repeating alert" summary. The net change
  is 22 more pages, all from Alertmanager or Grafana alerts.
- A new episode is offered with `repeat_count` 1, like any first sighting, so the
  LLM long-tail's persistence gate declines it. The long-tail's look comes on
  the repeat where the dedup run turns persistent (see
  [LLM long-tail](#llm-long-tail--the-un-ruled-path-plan-b)). A verified-fix
  episode restarts the run, so it gets its own look. A source-resolved episode
  does not, because its run already had one.

The dispatch result records which boundary fired, for example
`remediating: restart_container (run 1f3a9c2e; new episode after a verified fix)`.

**The circuit breaker is the bound.** Every attempt counts toward the
per-`(fingerprint, action)` breaker, whether it came from a first fire or a new
episode. A container that keeps wedging is restarted once per episode until
`max_attempts_per_window` attempts fall inside `window_minutes`. The next
episode then pages with
`Not auto-remediated (restart_container: circuit breaker tripped)`, and its
repeats stay quiet. The breaker is a rate, not a latch. Once the oldest attempt ages out of the window, the next episode is
remediated again.

**Size the window to the flapping you want to hear about.** With the defaults
(3 per 60 minutes), only a container that comes back within about 20 minutes of
each restart trips the breaker. One that wedges every 45 minutes is restarted
every time and never pages. That is the self-heal doing its job, but it also
hides a recurring fault. If a third restart in six hours should page, remove
the rule and add it back with `--max-attempts 2 --window-minutes 360` (there is
no in-place edit). Whether a twice-a-day wedge deserves a page, or is the known
behaviour the rule exists to absorb, is a per-rule call.

### The action registry

`poindexter/brain/remediation/registry.py` maps an `action_name` to an executor. Executors
**must be idempotent, reversible, and blast-radius-bounded, and must never raise**
into the loop (they return `ActionResult(status="failed", …)` instead). There are
three, each wrapping a primitive the brain already owns:

| `action_name`          | Params                    | Does                                                                                                                                                                                                                                                                                                                                      |
| ---------------------- | ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `restart_container`    | `{"container": "<name>"}` | `docker restart <name>` (inspect-then-restart, `brain_docker_restart_timeout_seconds`) via `brain_daemon.docker_restart_container`. Refuses the restart denylist, and a container that started moments ago (`skipped`) — see Safety guardrails.                                                                                           |
| `restart_host_service` | `{"service": "ollama"}`   | Restarts an allowlisted host systemd unit through the host Recovery Agent (`ollama` is `ollama-primary.service`), the same POST the probe path makes. Only after the brain has asked the service itself and got no answer. **Rules-only**: never offered to the LLM long-tail. See [Host services](#host-services--restart_host_service). |
| `run_auto_remediate`   | _(none)_                  | Re-runs `brain_daemon.auto_remediate` — the stuck-`in_progress` / stale-`awaiting_approval` `pipeline_tasks` sweep.                                                                                                                                                                                                                       |

Adding an action = register one more executor in `ACTION_REGISTRY` (+ the
primitive it wraps), and add it to `_KNOWN_ACTIONS` in
`services/remediation_rules_service.py`, which the CLI validates rules against
(a test fails until the two agree). An unknown `action_name` is `skipped` — it
never crashes the loop.

### Host services — `restart_host_service`

Ollama is not a container here. It runs as two host systemd units,
`ollama-primary.service` (:11434, the instance at `ollama_base_url`) and
`ollama-vision.service` (:11435, the pinned judge), so `restart_container` can't
touch it, and before this action the firefighter couldn't hold
`PoindexterOllamaDown`: the page landed first, and the probe path's
`recover_via_agent` restart ran 10 to 15 minutes later. `restart_host_service`
posts to the same [host Recovery Agent](#the-host-recovery-agent) with the same
call (`health_probes._call_agent_recovery`: agent URL and token from
`mcp_http_probe_recovery_url` / `mcp_http_probe_recovery_token` through the
brain's secret reader). It waits 45 s for the answer, longer than the agent's
own 30 s wait on `systemctl restart`, so a restart that takes 20 s is recorded
as done rather than as a failure. The record carries what the agent said, for
example `recovery agent: HTTP 200 — restarted ollama-primary.service (system)`.
The code is `poindexter/brain/remediation/host_services.py`.

**An allowlist, in code.** `host_services.HOST_SERVICES` names the services
this action may restart, and each entry carries its own check that the service
is really down, so adding one means writing that check. Today it holds only
`ollama`. The agent's other two services stay off it. `compose-reapply` isn't
a service restart: it recreates every drifted container, and
`compose_drift_probe` owns it with its own cap. `mcp-http` has its own
confirm-then-recover path in `mcp_http_probe`. `poindexter firefighter rule add`
refuses any other `service`, from a local copy of the allowlist kept equal to
the brain's by a test.

**It restarts only an Ollama that doesn't answer.** Before restarting, the brain
asks the primary for `/api/tags` itself (the container's `OLLAMA_URL`, else
`ollama_base_url`: the same instance the worker's gauge reads), twice, 5 s
each, a second apart. Any HTTP answer, an error status included, means the
server is up, and the action refuses (`skipped`), so the alert pages with the
reason:
`Not auto-remediated (restart_host_service: action skipped: restart_host_service: Ollama answers http://host.docker.internal:11434/api/tags from the brain (HTTP 200), so it is not down; a live server is not restarted).`
Only silence on both tries (refused, reset, timed out) lets the restart run.
The alert is one vantage point, the worker's. Of the zeros it recorded before
it went critical, every one the host journal could still check was the
worker's request never reaching Ollama, while Ollama answered everything else
in under 1 ms (see [Which brain notices page](#which-brain-notices-page)). A
restart then would kill live work and fix nothing. The check also makes a
mis-wired rule harmless: pointed at an alert that isn't an Ollama outage, it
finds Ollama answering and refuses. A URL that isn't `http(s)`, or a check
that fails in a way it can't classify, refuses too.

**Not gated on the GPU lock.** Restarting `ollama-primary` kills whatever it is
generating, which is why the brain's two paths that touch a healthy Ollama
wait: `ollama_embedding` defers while the GPU advisory lock is held, and
`ollama_runner_ram_watch` recycles only an idle runner. This action acts on an
Ollama that answers no one, so it is generating for no one. The lock would be
the wrong signal here, measured over the 324.5 h from 2026-09-15 to 09-28
(`gpu_task_sessions`):

- `media_render` held it for 32.6 h, 10% of the time, in sessions of 48 min on
  average, and image generation for 2.1 h more. A render holds GPU 0's device
  key, the same key every locked call to the primary needs (`render` and
  `llm_primary` are both `[0]` in `gpu_lock_scopes`), so no locked LLM call runs
  on the primary under it, and the render doesn't use Ollama. A lock gate would
  refuse the self-heal through every render and protect nothing.
- LLM calls held it for 8.7 h, since `dispatch_complete` takes
  `gpu.lock("ollama")` around each call. During an outage that holder is the
  pipeline's own call failing against Ollama, the thing the restart fixes.

What's left is an Ollama that accepts connections but answers nothing for
5 s, twice, while a runner still streams a reply. The restart loses that
reply. Nothing like it has been observed, and the probe path already restarts
in that state without asking.

**Rules-only.** `restart_host_service` is never in the catalog the LLM
long-tail sees (`registry.is_rules_only`), and a model that names it anyway is
refused as off-catalog. Its only target is Ollama, which the selector itself
runs on. The exclusion regex keeps Ollama's alerts away from the model, and
this keeps "restart Ollama" out of its answers to everything else, such as the
pipeline findings that make up nearly all of what reaches it (see
[What reaches the long-tail](#what-reaches-the-long-tail)).

**The rule for `PoindexterOllamaDown`**, added after the deploy (see
[Deploy order](#deploy-order-rules-come-last)):

```bash
poindexter firefighter rule add \
  --action restart_host_service \
  --alert PoindexterOllamaDown \
  --param service=ollama \
  --description "Ollama unreachable: confirm from the brain, restart ollama-primary via the Recovery Agent, page if Alertmanager hasn't resolved it by the verify."
```

It sets no `--verify-after`, so the verify waits the Alertmanager default, 600 s
([sizing the grace](#the-verify--what-counts-as-a-fix)). The rule's `for: 3m`
plus Alertmanager's 5 min `group_interval` is 480 s, which leaves 2 minutes for
the rule's 30 s evaluation interval and the brain's 30 s poll, the steps that
formula leaves out.
`test_the_alertmanager_grace_covers_a_resolved_notification_and_a_relapse`
reads the rule and fails if its `for:` outgrows the default. The circuit
breaker keeps the defaults (3 restarts per 60 minutes), so a fourth outage
inside an hour pages with `circuit breaker tripped`.

What the operator sees, in each case:

| Outcome                                      | When                                                                 | Page                                                                                                                                                        |
| -------------------------------------------- | -------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Restarted, and Alertmanager resolves it      | resolved notification at the next `group_interval` tick, about 5 min | none; a `remediation_verify` row with `result=resolved`                                                                                                     |
| Restarted, still firing                      | the verify, 600 s after the restart                                  | `[FIREFIGHTER] auto-remediation did not resolve PoindexterOllamaDown: attempted restart_host_service, still firing after 600s (…)`, on Telegram and Discord |
| Ollama answers the brain, or the agent fails | at once                                                              | the alert's own page, ending `Not auto-remediated (restart_host_service: …)` with the reason                                                                |

The probe path still runs alongside: `ollama_models` restarts `ollama-primary`
itself after three failed 5-minute probes. It needs at least 10 minutes of
outage to act, and the firefighter acts 3.5 to 5 minutes in (`for: 3m`, the
30 s rule evaluation, Alertmanager's 30 s `group_wait`, the brain's 30 s poll),
so it's the second attempt when the first didn't take. Once the firefighter's
restart works, the probe passes and its failure count resets.

**Stopping Ollama on purpose.** A deliberate `systemctl stop ollama-primary`
fires the alert after 3 minutes, and with the rule in place the firefighter
restarts it. Disable the rule first (`poindexter firefighter rule disable
--alert PoindexterOllamaDown`), or silence the alert in Alertmanager, and put it
back afterwards. The probe path would restart it anyway after 10 to 15 minutes,
as it always has.

### Operator-triggered restart — a third path into the same primitive

The operator console's Service Health panel Restart button (poindexter#909)
reaches `docker_restart_container` too, but through its own path — an
operator click isn't an alert, so it doesn't go through the firefighter's
allowlist/breaker/rate-cap machinery (that gating exists to bound _automated_
action; a human clicking a specific button on a specific container needs no
second-guessing). The worker has no docker.sock, so it can't act directly:

1. `POST /api/services/{container}/restart` → `services/service_restart_requests.py`
   inserts a `pending` row in `service_restart_requests` (worker-side, after a
   `poindexter-*` shape check).
2. `poindexter/brain/service_restart.py`'s own poll loop (`service_restart_loop`, ~10s
   cadence, mirrors `alert_dispatch_loop`) claims pending rows with
   `FOR UPDATE SKIP LOCKED` and calls `docker_restart_container` — the same
   function the `restart_container` remediation action above uses. An
   operator's row passes `force=True`, so it skips the recently-started guard
   too (below).
3. The row's `status`/`detail` are written back; the console polls
   `GET /api/services/restart/{id}` and reports the real outcome.
4. Either way, an `audit_log` row (`event_type='service_restart_completed'`)
   lands next to the firefighter's own `remediation_action` rows.

Two containers are **refused at enqueue time** with a `409` and a
`docker restart <name>` remediation string — `poindexter-brain-daemon` and
`poindexter-postgres-local` (glad-labs-stack#2505). Each one _hosts the queue_:
brain runs the poll loop that would restart it (so the process dies between the
`claimed` write and the `done` write), and postgres holds the table that write
targets. A queued intent for either could never reach a terminal row, and the
claim query only selects `status='pending'`, so nothing would reclaim it —
the request would strand in `claimed` forever behind the console's
honest-but-permanent "still in progress". Refusing beats queueing a request
that is guaranteed to strand. Both stay restartable by hand; that is what the
error tells the operator to do.

**The reclaim ladder's requests are guarded; operator clicks are not.** Rows
with `requested_by='gpu_vram_reclaim'` come from `gpu_scheduler`'s VRAM reclaim
ladder, which queues a restart when a sidecar answers `nothing_to_reclaim`
while the render GPU is short — a blind inference, since the worker has no
per-process view of the card. On 2026-09-17 that produced 35 restarts in three
hours, every one of an idle sidecar holding ~0.5 GB, because the card was full
of someone _else's_ work (the director LLM cold-loading 18.5 GB, ComfyUI at
27 GB mid-S2V); restarting image-gen mid-still-phase is how illustrations turn
into stock substitutes. Brain is the one process that sees both docker and the
gpu-exporter's per-pid metric, so before bouncing it resolves the container's
host pids (`docker top`) and sums their `nvidia_gpu_process_memory_mib`. Below
`vram_reclaim_min_freed_gb` (the ladder's own squat floor) — or when the
footprint is unknown — the row is finalized `done` with a `skipped — …` detail
and a `service_restart_skipped` audit row; never bounce blind. Master switch:
`vram_reclaim_restart_footprint_guard_enabled`; exporter address:
`gpu_exporter_metrics_url`. Enqueue also dedups: an open (pending/claimed)
intent for the same container is handed back (`deduped: true`) instead of a
second row being inserted.

**A second guard on the same rows: recently started (2026-09-28).**
`docker_restart_container` refuses a container that has been running for less
than `brain_docker_restart_min_uptime_seconds`, because a second restart lands
mid-startup ([the restart knobs](#core-service-monitor--degraded-vs-down-monitor_services)).
Whether a row meets it follows the same line as the footprint guard. An
operator's row (the console button, MCP, the CLI, console chat) passes
`force=True` and skips it, since a human clicking Restart is not the brain
second-guessing itself. A `gpu_vram_reclaim` row is automated, so it meets it.
One the guard refuses closes `done` with a `skipped —` detail and a
`service_restart_skipped` audit row, as a footprint skip does: handled, not
failed. The ladder asks again on its own cooldown if the card is still short.

For the same reason — any death between claim and finalize orphans a row —
each poll first sweeps `claimed` rows older than 10 minutes to `failed` with an
explanatory `detail` and a `service_restart_orphaned` audit row. It resolves to
`failed` rather than retrying: a restart is side-effecting and non-idempotent,
and we can't know whether the docker call landed before we died, so bouncing
the container on a guess is worse than reporting it.

### Safety guardrails

- **Master switch.** `ops_firefighter_enabled` (default `true`). Off → the loop
  is skipped entirely and every alert pages the old way.
- **Empty by default = inert.** Shipping enabled with **zero** `remediation_rules`
  rows is a no-op: nothing matches, nothing acts, everything pages as before.
  Rules are opt-in, one alert at a time.
- **Circuit breaker.** Per `(fingerprint, action_name)`: after
  `max_attempts_per_window` actions in `window_minutes` (rule-level override, else
  `ops_firefighter_max_attempts_per_window` / `ops_firefighter_window_minutes`)
  the firefighter stops acting and pages — a genuinely broken thing can't spin a
  restart loop. Counted from the `remediation_action` audit rows, so it survives a
  brain restart. It is also the only bound on re-remediating an alert that keeps
  coming back (see Episodes above), so size a rule's window to the recurrence you
  want paged.
- **Global rate cap.** `ops_firefighter_max_actions_per_hour` (default `10`)
  across all actions — a backstop when many alerts fire at once.
- **Allowlist.** `ops_firefighter_action_allowlist` (CSV, default empty = every
  registered action allowed). Set it to shrink what can run without deleting rules.
- **Restart denylist (blast radius).** `restart_container` refuses
  `poindexter-postgres-local` and `poindexter-brain-daemon` outright. These are
  **hardcoded** in `poindexter/brain/remediation/registry.py::_NEVER_RESTART` and are not
  switchable from the DB, because each destroys the record of its own restart:
  the brain _runs_ the executor, and postgres _holds_ `audit_log` — so the
  outcome row can never be written. (The console's manual-restart path refuses
  the same two, for the same reason.) `ops_firefighter_restart_denylist` (CSV,
  default empty) **adds** install-specific names on top; it is a union, never a
  replacement, so emptying it cannot re-open the two invariants. A refused
  restart returns a non-`ok` status, which means the alert **pages** — refusing
  is not the same as swallowing.

  Why hardcoded rather than trusting the picker: replaying the real
  `docker_port_forward_restart_skipped` alert — whose own annotation says the
  restart was skipped _because_ the target is a database container — models
  picked `restart_container` on `poindexter-postgres-local` at confidence
  **above** `ops_firefighter_min_confidence`, so the confidence gate would not
  have stopped it (`llama3.2:3b` 4/5 runs, `granite4.2:3b` 1/5). A better model
  moves that rate; only the guard makes it zero. The catalog description also
  names both containers as never-choose, which suppresses most picks at the
  source — the executor guard is the backstop for the rest.

- **Recently started: a second restart lands mid-startup.** `restart_container`
  refuses a container that has been running for less than
  `brain_docker_restart_min_uptime_seconds` (default `120`; see
  [the restart knobs](#core-service-monitor--degraded-vs-down-monitor_services)).
  Docker's own start time is the clock, so a restart by deploy-sync, compose or
  another brain path counts as well as the firefighter's own. The refusal is
  `skipped`, not `failed`, and like the denylist it is non-`ok`, so the alert
  **pages** now with the container's age in the reason. It is not held for a
  verify of a restart that never ran, and the audit row does not credit the
  firefighter with a fix. The breaker and the rate cap count the row as they do
  any `remediation_action`. The firefighter never forces past the guard: an
  automated caller does not get to.
- **Host services: allowlisted, and only when down.** `restart_host_service`
  restarts only the services in `host_services.HOST_SERVICES` (today `ollama`,
  hardcoded, each with its own is-it-down check), and only after the brain has
  asked the service itself and got no answer. A service that answers is
  refused, which pages. No LLM pick can run it (rules-only). See
  [Host services](#host-services--restart_host_service).
- **Firing alerts only.** A resolved row is never remediated. A probe's recovery
  row, or Alertmanager's resolved notification, carries the same alertname and
  fingerprint prefix as the firing alert, so before this guard (2026-09-24) a
  matched rule would have re-run its action against something that had just
  recovered. A row with no status counts as firing, as it does in the dispatcher.
- **Rules-only alerts.** An alert labelled `remediation=rules_only` can be acted
  on by a matching rule but never by the LLM long-tail. The container health
  watch sets it, because its alert covers GPU renderers mid-job and a busy
  worker.
- **Verify-then-page.** A successful action never silences an unfixed problem: if
  the alert is still firing after the grace window, it pages. Silence is earned
  only by the alert actually stopping. For an alert Alertmanager delivered, that
  takes its resolved notification. Alertmanager going quiet proves nothing (see
  [the verify](#the-verify--what-counts-as-a-fix)).
- **A failed fix pages where the alert would have.** The firefighter held the
  alert's own page, so the verify's page is the first the operator hears of it.
  It goes through the dispatcher's severity router (`_routed_notify`, the same
  one every alert page uses): a warning reaches Discord only, critical and error
  reach Telegram as well, and the force-Telegram list
  (`alert_force_telegram_event_types`) and a finding's `force_channel` apply as
  they did to the alert. A warning finding whose kind is delivered on Telegram
  (`findings.<kind>.delivery=telegram`) still pages its failed fix there. Every
  `remediation_action` records what the router needs: `alertname`,
  `alert_severity`, `alert_category` and `alert_force_channel`, from the labels
  the dispatcher routed the alert by, whether or not the row has a producer
  fingerprint.

  Until 2026-09-25 the verify called the notifier directly with
  `critical=False`, and the brain's notifier ignores that flag and sends to both
  channels. Every failed fix reached Telegram whatever its severity: both
  PyroscopeDown (warning) pages in that day's drill did.

  **An action with no recorded severity pages loud.** Two kinds of action lack
  one: any recorded before glad-labs-stack#4030, and, until 2026-09-25, one for
  an alert whose row had no producer fingerprint. Nothing says where their page
  belongs, so it goes to both channels, as every verify page did before. That
  page is the operator's only word of an alert whose page was held, and the two
  ways to be wrong are not equal: guessing warning could keep a critical alert
  off Telegram, guessing critical costs at most one Telegram message about a
  warning. On prod the fallback had nothing left to catch when it shipped: one
  such action ever (the 2026-07-04 drill), verified that day. An alert that
  had _no severity label_ is a different case. It records an empty severity,
  and its failed fix goes to Discord only, as its own page did.

- **A held page stays held.** A row the firefighter acted on gets no triage
  follow-up either. Triage threads its diagnosis under the page, and a held row
  has no page, so the diagnosis would go out on its own: a message about an
  alert that is being fixed. (Latent since Plan B; triage is currently off,
  `ops_triage_enabled=false`.) If the fix does not hold, the verify pages.
- **A page it let through says why.** When a rule (or the LLM) had an action for
  the alert but the firefighter did not hold the page, the page ends with the
  reason, for example
  `Not auto-remediated (restart_container: circuit breaker tripped).` A page for
  an alert with no rule carries no note.

### LLM long-tail — the un-ruled path (Plan B)

A rule covers a _known_ alert shape. For an alert with **no** rule, the
firefighter can still take a reasonable first action instead of paging blind: a
small **local** model (`ops_firefighter_model`, default `ollama/granite4.2:3b`)
picks one action from the registry catalog — or abstains. The selection never
runs in the brain (which ships asyncpg/httpx/urllib only, no LLM libs): the
brain POSTs the alert + the allowlisted catalog to the worker route
`POST /api/remediation/select`, the worker runs local Ollama and returns a
`{action_name, params, confidence, reason}` **constrained to the catalog it was
sent**, and the engine re-validates that pick before acting. Local-only by
policy — never a cloud LLM (`no_paid_apis`).

The path is gated. A gate that fails leaves paging as it was, with **no
inference call**:

- **Master switch.** `ops_firefighter_llm_longtail_enabled` (default `true`).
  Off → only the deterministic rule path runs, even with the firefighter
  enabled.
- **Persistence: one look per dedup run.** A one-off blip is never sent to the
  model. The long-tail acts only on a persistent alert:
  `repeat_count >= ops_firefighter_min_repeats` (default `2`) **or** firing for
  `ops_firefighter_min_age_minutes` (default `10`). A run's first row is never
  persistent, so it pages as usual. The dispatcher offers the alert again on
  the repeat where it _becomes_ persistent: persistent now, and not at the
  previous repeat. It reads this from `alert_dedup_state` (`repeat_count`,
  `first_seen_at`, `last_seen_at`) before counting the repeat, so it needs no
  extra state. With the defaults that is the run's second row. That row is a
  repeat the first row already paged for, so paging stays with dedup (it is
  suppressed, or it is the run's 30-minute summary). If the long-tail acts, the
  row is held and marked, for example
  `remediating: restart_container (run 1f3a9c2e; persistent at repeat 2 (44 min))`.
  Rules are not asked twice. A rule had the episode's first row, so a matching
  rule keeps the model out of the persistent repeat and does not run again.
- **Circular-dependency guard.** An alert whose name matches
  `ops_firefighter_llm_exclude_regex` (default
  `(?i)(ollama|gpu|vram|cuda|inference)`) is **never** sent to the model — you
  can't ask the LLM to fix the substrate it runs on. Those stay
  deterministic-rule-only. The other half is the catalog: `restart_host_service`,
  whose only target is Ollama, is rules-only, so the model is never offered
  "restart Ollama" as the answer to any other alert either.
- **Confidence.** A selection below `ops_firefighter_min_confidence` (default
  `0.6`) is not acted on.
- **Untrusted output.** The model's `action_name` must be one of the catalog
  names it was sent — re-validated on **both** the worker and the brain — so an
  off-list, malformed, low-confidence, or Ollama-unreachable selection degrades
  to _abstain_. Model quality affects the recovery _rate_, never _safety_.
- **Dry run.** `ops_firefighter_llm_dry_run` (default `true`). A pick that
  clears every gate, including the allowlist, the circuit breaker and the rate
  cap, is recorded but not run. See
  [Graduating the long-tail](#graduating-the-long-tail-from-dry-run).
- **The rules-only label and the restart denylist** apply here as they do on a
  first row (see Safety guardrails). A rules-only _action_ never reaches the
  model at all: `describe_catalog` leaves it out, and a pick that names it is
  refused as off-catalog.

Every look is visible on the alert's own row. The persistent repeat's
`dispatch_result` ends with what the model did, for example
`persistent at repeat 2 (44 min), not auto-remediated (no rule; llm abstained)`.
The **LLM long-tail looks by outcome** panel on the System Health board counts
those rows.

**Until 2026-09-25 this path never ran** (glad-labs-stack#4022). The
dispatcher offered only first rows, with `repeat_count` 1 and no age, and the
persistence gate refuses every one of those. Over 29 days prod logged 161
`/api/triage` requests and 0 `/api/remediation/select`. The 2026-07-07 smoke
test called the selector directly, which skipped that gate.

**Swapping the selector model.** `ops_firefighter_model` takes any local Ollama
tag (carry the `ollama/` prefix — it routes through `dispatch_complete`). Two
things constrain the choice:

- **Size.** Keep it in the ~2 GB class. The selector can fire while wan +
  image-gen are already resident, and a big pin turns an un-ruled alert into a
  VRAM eviction. This is the same reasoning that governs its sibling
  `ops_triage_writer_model`.
- **Thinking mode is handled for you.** The route sends Ollama `think: false` on
  every request, so a thinking model's reasoning channel never opens. On this
  path that is a correctness guard, not a tidiness one. Ollama's raw `/api/chat`
  returns reasoning in a separate `message.thinking` field, but the worker does
  not call it raw — it goes through LiteLLM, and **LiteLLM delivers the
  deliberation inline in `content`** (measured on `granite4.2:3b`: ~1.7–2.2 KB
  of "We need to respond with ONLY a JSON object…" ahead of the answer, with
  `reasoning_content` empty). The `<think>`-block stripping does _not_ rescue
  that — there are no tags to strip. So with thinking left on, triage returns
  deliberation as the operator's diagnosis and the selector hands the JSON
  parser a wall of prose.

The default is `ollama/granite4.2:3b` (IBM Granite, **Apache-2.0**). It replaced
`llama3.2:3b` on 2026-08-27 because the Llama 3.2 Community License is not
permissive and this value is a default in the open-source product — the same
audit that moved the `scripts/ops_sessions/` pins.

Selection quality was measured before the swap against 11 real un-ruled
`alert_events` rows and the shipping two-action catalog, 5 runs each (55 trials),
**over LiteLLM** — the transport the worker actually uses. Measure it that way if
you re-pin: the same model and flags scored 12/20 bad picks against Ollama's raw
`/api/chat` and 4/20 through LiteLLM, because LiteLLM applies its own sampling
defaults. Raw-API numbers will mislead you.

|                       | accuracy | wrong picks **above** the confidence gate | self-consistent | p50    |
| --------------------- | -------- | ----------------------------------------- | --------------- | ------ |
| `llama3.2:3b` (old)   | 23/55    | **27**                                    | 2/11            | 236 ms |
| `granite4.2:3b` (new) | 41/55    | **1**                                     | 6/11            | 261 ms |

The second column is the one that matters, because a pick below
`ops_firefighter_min_confidence` pages instead of acting — so it counts only the
wrong actions that would really have run. The old default produced 27 of them in
55 trials: restarting a container in response to _"tasks stuck in_progress"_
(4/5 runs), and restarting the wedged Postgres container that
`db_recovery_policy` exists to protect. **The license swap incidentally fixed a
live safety problem.** Granite's own failure mode is the opposite and the one you
want — it over-abstains on clear restarts (Glitchtip 2/5, Alertmanager 1/5),
which pages a human rather than acting wrongly.

Two configurations were rejected on the same measurements: `granite4.2:3b` with
thinking on plus constrained JSON decoding (34/55, 15x slower), and
`granite4.2:8b` (best accuracy at 51/55, but 4 wrong-acting picks, 18x slower, and
5.35 GB — too heavy for the 8-16 GB consumer target).

A valid pick then runs the **same allowlist → circuit-breaker → rate-cap →
execute → verify** machinery as a rule, recorded with `source="llm"` (plus
`confidence` / `model`) in its `remediation_action` audit row. The **Rule vs LLM
source split** and **LLM selector hit-rate per model** panels on the System
Health dashboard track how much the long-tail is doing and whether the model is
good enough.

**On a probe's alert, the verify waits out the alert's own cadence.** For a
probe, the verify calls an action resolved when the alert has not re-fired
since (see [the verify](#the-verify--what-counts-as-a-fix)). That only means
something once a re-fire was due. The persistent repeat of a run arrives a
median 44 minutes after its first row on prod, so a producer like that is
silent for the first 120 s whether the restart worked or not. An LLM action on
a probe's alert is therefore judged after `ops_firefighter_llm_verify_intervals`
(default `2`) of the alert's own re-fire intervals: the run's mean gap between
rows when the action ran. It is never judged sooner than the default grace. An
Alertmanager or Grafana alert keeps its 600 s grace, because its resolved
notification is evidence whenever it arrives. A rule keeps its own
`verify_after_seconds`, because its author knows the producer.
Replayed over 90 days with a model that always picks a restart, the flat
120 s window read **1,271 of 1,347** LLM actions as resolved. Each one would
have filed a false "self-heal worked" finding. Each recurrence then restarted
its dedup run as a new episode, paged, and got restarted again. With the
derived window the verify sees the re-fires: 274 resolved and 377 still
firing, out of 651 actions.

**The learning loop.** When an LLM-chosen action **resolves** (verified silent
success), the verify scan emits a `remediation_candidate_rule` **finding** —
surfaced on the Findings dashboard + `findings_list` — so you can promote the
proven fix to a durable `remediation_rules` row. Once promoted it runs
deterministically, with no inference call or persistence wait. A still-firing
attempt, or a rule-source resolve, emits nothing. A resolve cannot tell a fix
from an alert that stopped on its own. The dry-run review below shows how often
the second one happens.

### What reaches the long-tail

Measured by replaying prod's 90 days of `alert_events` (11,351 rows,
2026-06-28 to 2026-09-25) through the real dispatcher and engine:

- **709 persistent repeats**, one per dedup run of an un-ruled alert that
  repeated. 66 of them are refused by the exclusion regex (GPU and Ollama
  alerts). **643 reach the selector**: about 7 a day, 36 on the busiest day,
  17 in the busiest hour. They span 86 alert names.
- Nearly all are **pipeline and job findings** that no container restart
  fixes: `hero_render_fallback`, `run_taps:job_failure`,
  `critic_model_collision`, `qa_rail_degraded`, `topic_sanity_rejected`,
  `stale_task_reclaimed` and similar. The two actions the model is offered
  (`restart_container`, `run_auto_remediate`; `restart_host_service` is
  rules-only) fit very few of them. Here the
  model is mostly deciding whether to abstain, and a wrong restart is how it
  would hurt. `poindexter-worker` and `poindexter-prefect-worker` are not on the
  restart denylist. Restarting either interrupts pipeline work, and a
  prefect-worker restart mid-flow orphans the running flow run.
- Alertmanager alerts almost never reach it. AM re-sends a firing alert every
  4 hours (`repeat_interval`), longer than the 120-minute dedup window, so each
  re-send starts a new run with one row. When a resolved notification lands on
  a run's second row, it takes the persistent repeat and nothing is asked
  about it. Grafana-managed alerts re-send hourly, so their second row does
  reach the selector (`Traffic Anomaly`, `Pipeline Stalled`,
  `MonthlySpendHigh` and others).
- In dry run, and even if the model picked a restart for every one of the 643,
  **no paging decision changes**: 4,333 pages before and after.

### Graduating the long-tail from dry run

The long-tail ships observing (`ops_firefighter_llm_dry_run=true`). Each pick
that would have run is a `remediation_dry_run` row in `audit_log`. The row holds
the action, params, confidence and model, plus what a live action's verify
would have read: the verify window, the alert row acted on
(`alert_event_id`, `alert_fingerprint`, `alert_severity`) and the
`verify_signal`. The breaker, the rate cap and the verify scan never read that
event type, so a dry run changes nothing. Review a week of picks before
switching it on. The **LLM dry-run picks** table on the System Health board
shows each pick with `without_the_action`: how the verify would have judged
the alert if the action had done nothing, by the same evidence a live action
gets (see [the verify](#the-verify--what-counts-as-a-fix)). This query lists
the raw rows:

```sql
SELECT d.timestamp, d.details->>'alertname' AS alert,
       d.details->>'action_name' AS action, d.details->'params' AS params,
       d.details->>'confidence' AS confidence, d.details->>'reason' AS why,
       d.details->>'refused' AS executor_would_refuse,
       d.details->>'verify_signal' AS verify_signal,
       d.details->>'verify_after_seconds' AS window_seconds
FROM audit_log d
WHERE d.event_type = 'remediation_dry_run'
ORDER BY d.timestamp DESC;
```

What to look for:

1. **Every pick is an action you would take yourself.** Check the container in
   particular. A restart of `poindexter-worker` or `poindexter-prefect-worker`
   for a job failure is the failure mode to rule out. Add any container that
   must never be bounced to `ops_firefighter_restart_denylist`. Narrow
   `ops_firefighter_action_allowlist` if one action is the problem. A dry run
   never calls the executor, so it asks the executor's own refusal check
   instead. `executor_would_refuse` is set when a live run would have been
   refused, for example because the model picked the database.
2. **`without_the_action`.** `still firing` means a live action would have been
   tested for real, and paged if it failed. `stopped on its own` means the
   alert cleared without it, and a live run would have been credited with a fix
   it didn't make. A week of mostly `stopped on its own` means the long-tail
   would mostly collect false credit.
3. **The rate.** Live picks share `ops_firefighter_max_actions_per_hour` with
   the rules. A burst of LLM picks can use up the hour and leave a rule
   refused ("global rate cap").
4. **Alerts that deserve a rule.** A pick you agree with on an alert that
   recurs is better as a `remediation_rules` row: it runs on the first row,
   with no inference call and a verify window you choose.

Then `poindexter settings set ops_firefighter_llm_dry_run false`. The brain
reads it on the next 30-second cycle, with no restart. Setting it back to
`true` returns the long-tail to observing on the next cycle.

### Managing rules

Rules are **operational runtime state** — you add, tune, and **retire** them one
alert at a time as you learn which alerts are safely auto-recoverable — so they
live only in the `remediation_rules` table, seeded by **neither** the baseline
nor the operator overlay (a fresh install starts inert; see "Empty by default"
above). Manage them with `poindexter firefighter rule …`, a thin adapter over
`services.remediation_rules_service` (epic #1340 — the service owns the SQL, so
no hand-written `INSERT` is needed).

Discover which alerts are actually firing first (there's no CLI verb for the raw
`alert_events` feed):

```sql
SELECT DISTINCT alertname FROM alert_events ORDER BY 1;
```

Restart a wedged container when its liveness alert fires:

```bash
poindexter firefighter rule add \
  --action restart_container \
  --alert SomeSidecarDown \
  --param container=poindexter-<name> \
  --description "Restart <name> when its liveness alert fires; verify then page."
```

Kick the stuck-task sweep on demand (regex across a family of alerts):

```bash
poindexter firefighter rule add \
  --action run_auto_remediate \
  --match '(?i)task.*stuck' \
  --verify-after 180 \
  --description "Re-run the pipeline_tasks sweep when a stuck-task alert fires."
```

Inspect, tune in place, and retire — changes are live within one 30s dispatch
cycle (the loader re-reads the table each cycle; no brain restart):

```bash
poindexter firefighter rule list [--state enabled|disabled]
poindexter firefighter rule show 3            # or: --alert SomeSidecarDown
poindexter firefighter rule disable 3         # stop acting, keep the row
poindexter firefighter rule enable 3
poindexter firefighter rule rm 3              # or: --alert SomeSidecarDown (this sticks — nothing re-seeds it)
```

`add` **validates before it writes**: an unknown `--action`, a rule with neither
`--alert` nor `--match`, a `restart_container` rule missing
`--param container=…`, or a `restart_host_service` rule whose `--param service=…`
is missing or not on the host-service allowlist all fail loud — a rule the brain
could never run is a silent dead row, so it's rejected up front. Known actions
today: `restart_container`, `restart_host_service`, `run_auto_remediate`.
Optional per-rule circuit-breaker caps: `--max-attempts`,
`--window-minutes`, `--verify-after` (each falls back to the global default when
omitted). The default `--verify-after` depends on who produces the alert: 120 s
for a probe, 600 s for an alert Alertmanager or Grafana delivered (see
[sizing the grace](#the-verify--what-counts-as-a-fix)). PyroscopeDown,
PromtailDown and PoindexterOllamaDown, the Alertmanager rules on prod, set none
and get the 600 s.

**Only wire an action to an alert it can actually fix.** `restart_container`
targets **containers** — confirm the surface is one (`docker ps`) before pointing
a rule at it. Some surfaces are **host systemd units, not containers**, so a
`docker restart` can't touch them and the rule would act uselessly, then page:

- **Ollama** runs as `ollama-primary.service` (:11434) and
  `ollama-vision.service` (:11435). For `PoindexterOllamaDown`, use
  `restart_host_service` with `service=ollama` (see
  [Host services](#host-services--restart_host_service)), which restarts the
  primary. `OllamaNoModelsLoaded` is Ollama up with an empty library, which a
  restart doesn't fix.
- The **MCP HTTP server** is `poindexter-mcp-http.service`. It has its own
  confirm-then-recover path (`mcp_http_probe` → the agent's `mcp-http`, see the
  Recovery Agent below), and `restart_host_service` doesn't offer it.

**image-gen** and **wan** were host processes on the Windows host and are
containers on Linux (`poindexter-image-gen-server`, `poindexter-wan-server`),
but they hold GPU renders for minutes at a time, so no rule restarts them; the
container health watch marks its alerts rules-only for the same reason.
And note `run_auto_remediate` already runs unconditionally every brain cycle, so a
rule for it only adds an _on-demand_ re-run between cycles.

### Deploy order (rules come last)

The firefighter code is image-baked into the brain, and `remediation_rules` is
created by a worker-boot migration. After merging:

1. Worker boots → the `remediation_rules` table is created (empty).
2. Rebuild + recreate the brain so it has the firefighter code
   (`docker compose build brain-daemon && docker compose up -d brain-daemon`) —
   the 10-min deploy-checkout-sync does this automatically on a `poindexter/brain/` change.
3. _Then_ add your first rules with `poindexter firefighter rule add`, verified,
   one alert at a time.

Until step 3 the firefighter is live but inert (enabled, no rules). The
**Self-Healing / Remediation** row on the System Health dashboard shows silent
auto-recoveries, still-firing/paged counts, actions-by-type, and the latest
actions once rules begin matching.

The same order holds for a rule on a **new action** (`restart_host_service`
arrived 2026-09-28), and it has two halves to wait for. The brain image must
have the executor: until then the rule is an unknown action, and every firing
pages with `Not auto-remediated (restart_host_service: action skipped: unknown
action: restart_host_service)`. The `poindexter` CLI must run code that knows
the action too, since `add` validates against `_KNOWN_ACTIONS`. On the operator
box the CLI runs the main checkout, not the deploy clone.

## The detector / actor split

The brain daemon (`poindexter/brain/`) runs as a Linux container. It can **detect**
almost anything (it has the Docker socket, the DB, and the network), but there
are host-level recovery actions it **cannot** perform itself:

- **`docker compose up` for Windows bind mounts.** A Linux container running
  `docker compose up` resolves relative bind sources against its own `/app`
  cwd and mangles Windows `C:\` paths to `/app/C:\...`. The daemon then
  auto-creates those as empty directories and silently wipes the service's real
  config. So the brain must not run compose-up itself on a Windows host.
- **Restarting a host process** that is launched by the OS scheduler (e.g. the
  MCP HTTP server's logon task).

For these, the brain **detects** and delegates the **act** to the host
**Recovery Agent**, which runs on the host where the binds and the scheduler
resolve correctly.

```
 ┌─────────────────────────┐         POST /recover            ┌──────────────────────┐
 │  brain probe (container) │  ──── {"service": "..."} ───▶    │  Recovery Agent (host)│
 │  detects the problem     │      Authorization: Bearer       │  port 9841            │
 └─────────────────────────┘                                   │  runs the host action │
            ▲                                                   └──────────┬───────────┘
            │ next cycle re-probes; cap escalates if unfixed              │
            └────────────────────────────────────────────────────────────┘
```

## The host Recovery Agent

`scripts/recovery-agent.py` — a stdlib-only HTTP server the brain POSTs to for
host-level recovery. It runs on the host (started windowless at logon by the
"Poindexter Recovery Agent" Scheduled Task via `scripts/recovery-agent.cmd`).

- **Bind:** `0.0.0.0:9841` (reachable from containers via
  `host.docker.internal`).
- **Auth:** `Authorization: Bearer <token>`, where the token is read from
  `POINDEXTER_RECOVERY_TOKEN` or the `poindexter_recovery_token` key in
  `~/.poindexter/bootstrap.toml`. The same token lives in `app_settings`
  (currently `mcp_http_probe_recovery_token`) so the brain probes can read it.
- **`GET /healthz`** → `200` liveness.
- **`POST /recover`** with `{"service": "<name>"}` → runs the action registered
  for that service.
  (`GET /tasks`, which reflected host Windows Scheduled Task status back to the
  brain, was removed 2026-08-08 with its only consumer — see
  [Host scheduled-work liveness (systemd)](#host-scheduled-work-liveness-systemd).)

### Linux recovery agent (Pop!_OS, 2026-08-23)

On Linux the agent runs as `poindexter-recovery-agent.service`
(`infrastructure/systemd/`, `Restart=always` — systemd is the own-liveness
watchdog, so `recovery-agent-watchdog.ps1` has no Linux counterpart) and the
action registry switches to `_LINUX_SERVICES`, whose surfaces are systemd units:

| Service           | Kind      | Action                                                  | Called by                                                                                                           |
| ----------------- | --------- | ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `ollama`          | `systemd` | `sudo -n systemctl restart ollama-primary.service`      | the `ollama_models` / `ollama_embedding` probes (`recover_via_agent`), and the firefighter's `restart_host_service` |
| `mcp-http`        | `systemd` | `sudo -n systemctl restart poindexter-mcp-http.service` | `mcp_http_probe`                                                                                                    |
| `compose-reapply` | `compose` | `start-stack.sh up -d --no-build` (unchanged)           | `compose_drift_probe`                                                                                               |

Install (deploy clone on `origin/main`):

```bash
sudo install -m 644 ~/.poindexter/deploy/glad-labs-stack/infrastructure/systemd/poindexter-recovery-agent.service /etc/systemd/system/
# render User= / WorkingDirectory= / ExecStart= for your login. The installer only
# refreshes a unit that is already installed, so it comes after the copy above
# (or edit those three lines by hand and run `sudo systemctl daemon-reload`):
bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/install-deploy-sync.sh --no-start
sudo systemctl enable --now poindexter-recovery-agent
curl -s http://localhost:9841/healthz   # → 200
```

The service user needs passwordless sudo for exactly the two restarts (same
posture as docker-watchdog's `systemctl restart docker`):

```
# /etc/sudoers.d/poindexter-recovery  (visudo -cf before installing)
<user> ALL=(root) NOPASSWD: /usr/bin/systemctl restart ollama-primary.service, /usr/bin/systemctl restart poindexter-mcp-http.service
```

The agent reads `scripts/recovery-agent.py` once, at start, so running from the
deploy clone keeps only the file current. The deploy pass restarts the agent
when that file changes, and holds the restart while an action is in flight
(step 8b, see [ci-deploy-chain.md](ci-deploy-chain.md)). When the deploy-sync
timer runs as this same user, add
`/usr/bin/systemctl restart poindexter-recovery-agent.service` to the grant;
without it the pass notes the missed restart and retries it every pass.

Once the unit is installed, `install-deploy-sync.sh` keeps it on its template
(stack#4232): it re-renders `User=`, `WorkingDirectory=` and `ExecStart=` onto the
deploy clone, and `try-restart`s the agent only when a non-comment line changed.
It never installs or enables the agent, which needs the token and the grant above.
Unlike step 8b it does not wait out a recovery action already in flight, and a
restart kills one, so run it when the brain is quiet. A value that is specific to
this host belongs in a drop-in (`sudo systemctl edit poindexter-recovery-agent.service`),
which the installer never touches. Details, and why the installed file's own lines
are not preserved, are in [ci-deploy-chain.md](ci-deploy-chain.md).

Then point the brain at it: `poindexter settings set mcp_http_probe_recovery_url
http://host.docker.internal:9841/recover` (the token is already shared via
`mcp_http_probe_recovery_token` / bootstrap `poindexter_recovery_token`).
Without the URL, every `recover_via_agent` remediation logs
`[SELF-HEAL] FAILED — recovery agent URL/token not configured` and pages —
which is what the operator saw for the `ollama_embedding` false positives
before stack#3300.

### Action kinds

The agent's `SERVICES` registry maps each service name to an action kind:

| Service           | Kind      | Action                                                                        |
| ----------------- | --------- | ----------------------------------------------------------------------------- |
| `mcp-http`        | `task`    | `Start-ScheduledTask "Poindexter MCP HTTP"` — restart the MCP HTTP server.    |
| `compose-reapply` | `compose` | `start-stack.sh up -d --no-build` — reconcile drifted containers to the spec. |

Adding a recoverable surface = add a row to `SERVICES` (+ register the caller on
the brain side). The `compose` action is **fire-and-forget** (a reapply can take
well over a minute); the agent dispatches `start-stack.sh` and returns
immediately, and the calling probe confirms success on its next cycle.

`start-stack.sh` is located without hard-coding the clone's directory name:
`POINDEXTER_START_STACK` env → `~/.poindexter/deploy/*/scripts/start-stack.sh`
(the auto-synced deploy clone) → `~/.poindexter/scripts/start-stack.sh`. Git
Bash is resolved from `git`'s own location (never the PATH `bash`, which on
Windows is WSL and can't see Docker or the `C:\` binds).

### Request timeout

`RecoveryHandler.timeout` is set (matches `TASK_TIMEOUT_SECONDS`, 30s) so a
client that connects and never completes a request line doesn't occupy its
handler thread forever — `handle_one_request()`'s blocking read now has a
bound, catches the resulting `TimeoutError` itself, and closes the connection
cleanly (logged, not a stack-trace dump). Note this bounds _thread lifetime
per silent connection_, not overall server responsiveness: `ThreadingHTTPServer`
already dedicates one thread per connection, so a hung connection was never
able to block a _concurrent_ request even before this fix — confirmed by
reproduction (20 simultaneous connect-and-silent clients, a fresh request
still served in the same call). The real value is preventing unbounded thread
accumulation under a sustained pattern of incomplete connections (a port
scanner, a misbehaving health-check client with no timeout of its own).

### Own-liveness watchdog

The "Poindexter Recovery Agent" Scheduled Task triggers **at logon, one-shot,
non-repeating** — nothing relaunches the agent if it crashes or wedges until
the next logon/reboot. A service can't reliably report its own liveness for
the purpose of restarting itself (if it's down, it can't answer the probe that
would trigger its own recovery), so this needs a genuinely separate process —
the same reason [`docker-watchdog.ps1`](../../scripts/docker-watchdog.ps1)
exists for the Docker engine.

`scripts/recovery-agent-watchdog.ps1` mirrors that pattern: a real `GET
/healthz` (not a port-open or process-alive check — those don't catch "port
held, TCP accepts, but no HTTP response ever completes"), a confirm-before-recycle
recheck (`-WedgeConfirmSeconds`, default 30s) so a transient blip doesn't
trigger an unnecessary restart, and `Stop-ScheduledTask` + `Start-ScheduledTask`
on the agent's task if still unhealthy. It needs to run **elevated**
(`-RunLevel Highest`, same as `docker-watchdog.ps1`'s own task) because
`Stop-ScheduledTask` against the (elevated) Recovery Agent task fails with
"Access is denied" from a non-elevated caller, even as the same Windows user.

Modes: bare invocation (one-shot check), `-Loop -IntervalSeconds N`, and
`-Install`/`-Uninstall` to register its own 5-minute repeating Scheduled Task
(`"Poindexter Recovery Agent Watchdog"`). Installing registers a persistent
elevated background task — run `-Install` yourself rather than scripting it
unattended.

## Core service monitor — degraded vs down (`monitor_services`)

The oldest self-heal: every 5-minute cycle `brain_daemon.monitor_services`
probes the core surfaces (`site`, `api`, `worker`, exporters) and can
`docker restart` the worker. Two rules, both earned by the 2026-08-15
"API down" incident (the brain restarted a worker that was merely busy,
twice in one night, cancelling an in-flight media render):

- **Degraded ≠ down.** The worker's `/api/health` deliberately answers
  **503** while `{"status": "degraded"}` (DB pool pressure, startup error)
  so load balancers can shed on the status code. `check_json_status`
  parses the body even on HTTP errors: a "degraded" body is **up** — the
  knowledge graph records `degraded`, a routine **Discord #ops** notice
  (`notify_discord_ops`) fires on the transition (plus a recovery notice
  when it clears), and there is **no restart and no Telegram page**. Until
  2026-09-25 these two notices went to the unset lab-logs webhook and were
  dropped; see [Which brain notices page](#which-brain-notices-page).
  Restarting a busy worker cancels the in-flight work that caused the
  pressure and creates the 40-90 s outage the alert claims.
- **Hard-down restarts are gated on consecutive failures.** No response at
  all (refused / timeout / DNS / non-health HTTP error) increments a
  per-service counter; the auto-restart fires only at
  `app_settings.brain_restart_consecutive_failures` consecutive failed
  cycles (default **2**, i.e. ~5 min of confirmed downness), then keeps
  firing each failing cycle. The **critical-alert triage path is not
  gated** — it still fires from the first failed cycle, so detection speed
  is unchanged; only the side-effecting heal waits for confirmation. The
  counter is in-memory: a brain restart forgives it, costing at most one
  extra cycle before a genuine heal.
- **A restart that works is a notice, one that fails is a page.**
  `restart_service` posts `Auto-restarted <container>` to Discord #ops and
  does not page, per the principle above. Every failure branch pages
  Telegram + Discord: the restart returned non-zero, the Docker CLI is
  missing, the call raised, or the service has no container mapping.

Related knob: `brain_docker_restart_timeout_seconds` (default 90) bounds the
`docker restart` subprocess on every path the brain restarts a container
through. All of them go through one implementation,
`docker_utils.restart_container` (`poindexter/brain/docker_utils.py`):

- `restart_service`, this monitor's heal;
- `docker_restart_container`, the firefighter's `restart_container` action
  and console restart requests (see [The action registry](#the-action-registry));
- the `health_probes` `REMEDIATIONS` self-heal (`worker_error_rate`,
  `stuck_tasks` and `public_site` restart the worker; `grafana_datasources`
  restarts Grafana). A probe result can decline its self-heal with
  `"self_heal": False`. `worker_error_rate` does so when its verdict is "most
  runs are failing": runs execute in Prefect flow subprocesses, so restarting
  the API worker would fix nothing and would repeat every cooldown until the
  window cleared. It still restarts a worker that does not answer;
- the probes that restart what they watch, each through a `restart_fn` seam
  typed `docker_utils.RestartFn` that it calls with the pool:
  `migration_drift_probe` (the worker), `backup_watcher`,
  `offsite_backup_watch`, `auto_embed_watch`, `postiz_queue_watch`,
  `docker_port_forward_probe`, `sidecar_ram_watch` and `comfyui_ram_watch`.

`docker restart` waits out the container's `stop_grace_period` before it
kills and starts it, and the worker's is 75 s, so the timeout must exceed the
longest grace of anything these paths restart. The old hardcoded 30 s here
was shorter than the worker's graceful stop (~30-45 s), so every worker heal
paged a misleading "Restart failed: timed out" while dockerd completed the
restart fine (2026-08-15). The knob fixed `restart_service` only. Until the
shared helper (2026-09-28) the firefighter and console path still waited a
hardcoded 30 s and the self-heal 60 s, both under the worker's grace. The
probes kept their own 30 s or 60 s until they moved onto the helper too, and
`migration_drift_probe` restarted the worker on 30 s and paged critical
("FAILED to restart") when it ran out. A restart that does outlive the
timeout still fails, and says so: "did not return within Ns … dockerd may
still complete it". Moving the probes onto the knob also raises their worst
case: a hung restart now holds a probe for up to 10 s of inspect plus the
knob, where it used to be 30 s or 60 s. The cycle watchdog,
`brain_cycle_timeout_seconds`, is 240 s.

Second knob: `brain_docker_restart_min_uptime_seconds` (default `120`; `0` turns
it off) is how long a container must have been running before the brain
restarts it again. Several of the paths above can restart the same container,
usually the worker, in one 5-minute cycle: `worker_error_rate`, `stuck_tasks`
and `public_site` each restart it on their own cooldown, `migration_drift_probe`
and `restart_service` restart it too, and deploy-sync restarts it when the
deploy clone's HEAD advances. The worker takes 40-90 s to come back, so a
second restart lands mid-startup and kills it. The `docker inspect` that checks
the container exists also reads docker's own `State.StartedAt`, and a container
that has been `running` for less than the window comes back as
`RESTART_RECENTLY_STARTED` without being restarted. Docker's timestamp counts
every restart, whoever made it: deploy-sync, compose and the restart policy as
well as the brain's own paths, which a record kept inside the brain would miss.

- **Only a `running` container is guarded.** One that is exited, restarting or
  created is not mid-startup, and it is the one that needs the restart. A
  container its restart policy keeps restarting is guarded whenever it is caught
  `running`; the loop itself is `container_restart_loop_probe`'s to page.
- **A guard that cannot decide restarts.** A `StartedAt` the helper cannot read,
  or one in the future because the clock stepped, restarts the container anyway
  and logs a WARNING. The guard is a safety net, and it must not stand between the
  brain and a wedged container. An unusable knob value falls back to the default
  the same way, so a typo does not switch the guard off. Only `0` does.
- **An operator's restart is forced.** `force=True` skips the guard, and only
  the console queue passes it, for a row an operator asked for. Every
  automated caller meets the guard: the `RestartFn` seam the probes take does not
  carry `force`, and the firefighter never passes it.
- **It sees a restart that has started, not one that is still stopping.**
  `StartedAt` moves when the start phase completes, and the stop phase of a
  restart can run for the container's whole grace period (the worker's is 75 s).
  So the guard covers the case it was written for: the cycle's monitor, heals and
  probes run one after another, and each waits for its restart to return. It
  cannot cover two brain tasks restarting the same container at the same instant.
  The main cycle, the alert dispatcher and the console queue are separate tasks.
- **Keep it under the 300 s brain cycle.** Over it, a restart the brain made
  itself would also hold off the next cycle's heal.

The helper runs the `docker inspect` pre-check for every caller, and two answers
to it mean the container was not restarted. **Missing** (`RESTART_MISSING`) is
docker's own "no such container", which is the compose recreate window
(`docker compose up --force-recreate` leaves the name unbound for a second or
two). Only that wording counts: a docker daemon the brain cannot reach fails the
inspect too, and that is an error, not a window. **Recently started**
(`RESTART_RECENTLY_STARTED`) is the guard above. Neither is a failed restart.
Each caller decides what it means, and every caller names both, because a
catch-all failure branch would page (`restart_service`, the self-heal,
`migration_drift_probe`) or record a failed action (the firefighter) for a
restart that was declined on purpose. A ratchet at the end of this section fails
a caller that does not name `RESTART_RECENTLY_STARTED`.

**What a restart that was not attempted means**, per caller. The monitor, the
self-heal and the probes page or notify on neither outcome, and none of them
waits or re-checks, because there is no restart to verify and the next cycle
checks the container as it then is. The firefighter and the console queue report
through their audit rows instead, and the firefighter's engine pages the alert
itself, as it does for any action that did not run:

| Caller                                                                             | Missing mid-recreate                                                                                                                                                                                                                                                    | Started moments ago                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `restart_service` (this monitor's heal)                                            | Skipped quietly; an INFO log.                                                                                                                                                                                                                                           | Skipped quietly; an INFO log. Nothing is lost by waiting: the window is shorter than a cycle, so a service still down on the next pass is restarted. Not a heal (no notice) and not a failure (no page). The critical-alert path above is separate and still pages.                                                                                                                                                                                              |
| `health_probes` self-heal                                                          | Skipped quietly. The cooldown, stamped before the attempt, still stands and keeps its next attempt off the freshly recreated container.                                                                                                                                 | Skipped quietly, and the cooldown stands the same way. The three worker heals each have their own cooldown, so one bad cycle used to run all three back to back; now the first restarts it and the other two stand down. A `restart_multiple` heal is quiet only when every container was missing or recent.                                                                                                                                                     |
| Firefighter `restart_container`                                                    | `failed`, with `container … not found (likely mid-recreate)`; the engine pages now.                                                                                                                                                                                     | `skipped`, with the container's age in the detail. Non-`ok`, so the engine pages now, as it does for a denylist refusal. The audit row says `skipped`, not `failed`. See Safety guardrails.                                                                                                                                                                                                                                                                      |
| Console restart request (`service_restart`)                                        | The row closes `failed` with the same detail.                                                                                                                                                                                                                           | An operator's row is forced, so the guard never applies. A `gpu_vram_reclaim` row meets it and closes `done` with a `skipped —` detail and a `service_restart_skipped` audit row.                                                                                                                                                                                                                                                                                |
| `migration_drift_probe`                                                            | No "FAILED to restart" page and no health wait: the replacement applies pending migrations at boot. It uses one of `migration_drift_recover_max_attempts`, so a worker that stays missing ends at the exhaustion page. Audited `probe.migration_drift_recover_skipped`. | No page and no health wait: a second restart would kill the worker while it boots, and applying migrations is what its boot does. It uses one attempt too, so a worker that keeps being restarted under the probe still ends at the exhaustion page. Status `recover_worker_recently_started`, audited `probe.migration_drift_recover_skipped` with `restart_status` and `uptime_seconds`.                                                                       |
| `backup_watcher`, `offsite_backup_watch`, `auto_embed_watch`, `postiz_queue_watch` | No retry-delay wait and no re-check. It uses one retry, so a container that stays missing still escalates (the offsite tier critical, as before). Status `container_missing`, audited `probe.<watch>_restart_skipped`.                                                  | The same, with status `container_recently_started`. It uses one retry, so the guard holds a restart off but cannot postpone the escalation for a container that keeps being restarted under the watch. That matters most for the offsite tier, whose critical alert is its only page. The audit row carries `restart_status` and `uptime_seconds`. The Postiz watch counts an unreachable API as wedged, so a Postiz still starting up is the case this catches. |
| `docker_port_forward_probe`                                                        | No cap slot, no failed-recovery count, no alert: the replacement gets a fresh forward. A container that stays gone is the existence check's `unwatched`. Audited `docker_port_forward_container_missing`.                                                               | No cap slot, no failed-recovery count, no alert: its forward is at most seconds old. A forward that is still stuck once the window has cleared meets the ordinary cap and give-up. Audited `docker_port_forward_container_recently_started`.                                                                                                                                                                                                                     |
| `sidecar_ram_watch`, `comfyui_ram_watch`                                           | Neither a recycle nor a failure: no finding and no cooldown stamp. The replacement's new process returns the memory anyway.                                                                                                                                             | Neither a recycle nor a failure: no finding and no cooldown stamp. A footprint this soon after a start is what the process loaded, not growth, so a recycle would return nothing the start did not. Status `container_recently_started`.                                                                                                                                                                                                                         |

Every other outcome keeps each caller's own handling. A failed or timed-out
restart is still `migration_drift_probe`'s critical page. The four watches and
the port-forward probe write a restart-failed audit row, with a warning notify
only when the docker CLI is missing. The RAM recycles emit their
`sidecar_ram_recycle_failed` or `comfyui_ram_recycle_failed` finding. A docker
daemon the brain cannot reach used to be skipped by `restart_service` as
"mid-recreate"; now it pages as a failed restart.

The ratchets in `tests/unit/brain/test_docker_utils_restart.py` fail if any
other brain module runs `docker restart` itself, or calls the helper (or one of
its seams) without naming `RESTART_RECENTLY_STARTED`.

## Liveness probes

The brain runs these every 5-minute cycle. Two patterns:

**HTTP/inspect probes** — actively check a surface, recover, cap, page:

| Probe                                           | Watches                                                                                       | Detect                                                                                                                                                                                                                                                                                                     | Recover                                                                                                                                         | Escalate                                                             |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `poindexter/brain/mcp_http_probe.py`            | MCP HTTP server (`:8004`)                                                                     | `GET` discovery endpoint                                                                                                                                                                                                                                                                                   | launcher (host process) or host-recover (`mcp-http`)                                                                                            | page after cap                                                       |
| `poindexter/brain/outlet_guard_probe.py`        | the PC's own wall plug (Shelly, `SHELLY_PSU_URL`) + UPS on-battery flag                       | `Switch.GetStatus`: relay off + input voltage present + NUT `ups_status{flag="OB"}`                                                                                                                                                                                                                        | `Switch.Set on` via the plug's local RPC (pre-restore `source`/`errors` snapshot carried in the page)                                           | page critical after cap; fail-closed when the UPS can't be confirmed |
| `poindexter/brain/compose_drift_probe.py`       | container vs compose spec                                                                     | `docker inspect` vs YAML                                                                                                                                                                                                                                                                                   | host-recover (`compose-reapply`) — see below                                                                                                    | page after cap                                                       |
| `poindexter/brain/docker_port_forward_probe.py` | published host ports — 12 HTTP sidecars + Postgres `:5433` (`docker_port_forward_watch_list`) | internal-OK + external-FAIL: HTTP `GET`, or a credential-free libpq `SSLRequest` for `probe_type=postgres` entries. Postgres entries ALSO get a real-auth tier (one `asyncpg.connect()`) once SSLRequest reports healthy, to catch SCRAM-corrupted proxies the SSLRequest round trip can't see — see below | HTTP entry: `docker restart` → re-probe. DB entry, restart proven ineffective, or scram-corrupted auth: **alert-only** (no restart) — see below | page after cap                                                       |

**Heartbeat/freshness probes** — read the newest success row a service stamps in
`audit_log`; if it's too old, the service is wedged:

| Probe                                      | Heartbeat event            | Stale → recover             | Escalate severity         |
| ------------------------------------------ | -------------------------- | --------------------------- | ------------------------- |
| `poindexter/brain/offsite_backup_watch.py` | `offsite_backup_succeeded` | `docker restart` → re-check | critical (data-loss risk) |
| `poindexter/brain/auto_embed_watch.py`     | `auto_embed_succeeded`     | `docker restart` → re-check | warning (search degrades) |

Minimal sidecar images (promtail, pyroscope) ship no shell or HTTP client, so an
in-container Docker `HEALTHCHECK` is impossible. Their liveness is an **external**
Prometheus rule instead (`up{job="..."} == 0` in
`infrastructure/prometheus/alerts/observability-sidecars.yml`).

## A fresh install starts quiet

The quick-start CI run of 2026-10-12 recorded **21 operator pages** on a clean
install, before its first post was done. None of them was a fault:

- **19 × "Operator surface unreachable"** from `operator_url_probe`. The brain
  starts first (the worker waits for it to be healthy), so its first probe
  saw the API, Grafana and Prefect still booting. It also probed every seeded
  `*_url` setting, including services the default install doesn't run
  (ComfyUI, RIFE, Postiz, GlitchTip, Langfuse, Loki/Tempo/Pyroscope, the UPS
  exporter). Now a surface pages when it **stops** answering. Each surface's
  last good answer is kept in `brain_knowledge`
  (`entity='probe.operator_url.<surface>'`, `attribute='last_ok_at'`). One
  that has never answered is logged and listed in the run's
  `never_reachable` summary, not paged. To page those too, set
  `operator_url_probe_page_never_reachable=true`. If the state can't be read,
  every failure pages, as before. A surface that has worked pages after
  `operator_url_probe_alert_after_failures` (2) failed runs in a row, not on
  the first: a deploy restarts the worker for about a minute, and a probe that
  landed in it paged the API surfaces 23 times in 14 days. The count is kept
  beside `last_ok_at` (`attribute='consecutive_failures'`).
- **"Restore test FAILED — latest backup may be corrupt"**: the backup jobs
  dump the moment they start, before any post or audit row exists, and the
  migration smoke ran before the worker was up. `restore_test_probe` now
  skips an install younger than `restore_test_min_install_age_hours` (24,
  measured from the first `schema_migrations` row).
- **"Branch-drift canary cannot run"**: the canary compares the operator's
  bind-mounted checkout with the private repo through `gh_token`, which a
  fresh install has neither of. `branch_drift_probe_enabled` now defaults to
  `false`, and the operator overlay turns it back on for the Glad Labs rig.

## Probe schedules survive a restart

`health_probes.py`, `business_probes.py` and `post_performance_probe.py` run
each probe on its own interval: `PROBE_SCHEDULES` for the health probes, and
an `*_interval_minutes` setting for each of the others. Every run's time is
written to `brain_knowledge`, and a new brain process reads those rows back
on its first cycle (`poindexter/brain/probe_schedule.py`). A restart no
longer makes every probe due at once.

It used to. The last-run times lived only in memory, and the brain restarted
111 times in the 30 days to 2026-09-25. 111 of `post_performance`'s 120 pages
and all 31 of `webhook_freshness`'s alerts came within 15 minutes of a
restart. Their 24-hour intervals had not elapsed; the new process had no
record of the old one's runs.

| Column      | Value                        |
| ----------- | ---------------------------- |
| `entity`    | `probe.<name>`               |
| `attribute` | `last_run_at`                |
| `value`     | ISO-8601 UTC time of the run |
| `source`    | `probe_schedule`             |

The rows sit beside each probe's `health_status` row. Keep the `probe.`
prefix: the knowledge topic source (`services/topic_sources/knowledge.py`)
skips `probe.` entities when it mines `brain_knowledge` for blog topics.

When did each probe last run?

```sql
SELECT entity, value FROM brain_knowledge
 WHERE attribute = 'last_run_at' AND source = 'probe_schedule'
 ORDER BY value DESC;
```

To make a probe run on the next cycle, delete its row, then restart the brain.
The running process keeps its own copy of the time until it restarts.

```sql
DELETE FROM brain_knowledge
 WHERE entity = 'probe.post_performance' AND attribute = 'last_run_at';
```

Every failure falls back to running the probe, because an extra run can be
recovered from and a probe that never runs is silent:

- The table is read once per process. If that read fails, it is retried each
  cycle, and until it succeeds probes run as if they had never run.
- A failed write logs a warning. This process's schedule is unaffected; only
  a restart before that probe's next run would run it early.
- A value that doesn't parse is ignored. One dated in the future counts as
  now, so it can delay a probe by one interval but never disable it.

## Failure counts and self-heal cooldowns survive a restart

`health_probes.run_health_probes` sends a probe's failure notice on its third
failure in a row (`ALERT_AFTER_FAILURES`) and runs a probe's self-heal at most
once every 15 minutes (`REMEDIATION_COOLDOWN`). Each count and each self-heal's
start time is written to `brain_knowledge`, and a new brain process reads them
back on its first cycle (`poindexter/brain/probe_failure_state.py`). Three
failures in a row now means three runs in a row, whether or not the brain
restarted between them.

Both used to live only in memory. Over the 30 days to 2026-09-28 (Loki,
`container="poindexter-brain-daemon"`) the brain restarted 91 times, and 50
failure streaks crossed a restart and started again from one. Leaving out
`publish_rate`, whose notices Prometheus owns:

- 8 of the 19 failure notices announced a streak a second time
  (`pipeline_throughput` 5, `cadence_slo` 2, `approval_queue` 1).
- 4 streaks of three or more failures were never announced: `traffic_anomaly`
  (10 failed runs in four hours, each the first run after one of nine
  restarts), `quality_trend` twice, and `worker_error_rate`.
- 3 announced streaks ended with no recovery notice, because the process that
  saw the probe pass had not announced the streak itself.

Most of that window predates the schedule fix above, when a restart also ran
every probe at once, so streaks built faster than they do now. The
`worker_error_rate` streak was three runs in six minutes during a deploy. With
schedules persisted, the same three failures take at least ten minutes.

After a restart, a self-heal could also run again sooner than 15 minutes after
the previous one.

| Column      | Consecutive failures         | Last self-heal                          |
| ----------- | ---------------------------- | --------------------------------------- |
| `entity`    | `probe.<name>`               | `probe.<name>`                          |
| `attribute` | `consecutive_failures`       | `last_remediation_at`                   |
| `value`     | the count, `0` while passing | ISO-8601 UTC time the self-heal started |
| `source`    | `probe_failure_state`        | `probe_failure_state`                   |

Which probes are failing, and for how many runs?

```sql
SELECT entity, value::int AS consecutive_failures, updated_at
  FROM brain_knowledge
 WHERE source = 'probe_failure_state' AND attribute = 'consecutive_failures'
   AND value <> '0'
 ORDER BY value::int DESC;
```

To make a probe's next failure start a new streak, delete its
`consecutive_failures` row, then restart the brain. Deleting its
`last_remediation_at` row the same way lets a self-heal run before its
cooldown ends. The running process keeps its own copy until it restarts, and
writes the count back the next time it changes. This deletes both rows for one
probe:

```sql
DELETE FROM brain_knowledge
 WHERE entity = 'probe.worker_error_rate' AND source = 'probe_failure_state';
```

How the state is kept:

- A count is written only when it changes: on each failure, and on the pass
  that ends a streak. A passing probe writes nothing per run. A probe with no
  row yet writes one `0` the first time it passes.
- The count is per run, not per hour. A probe that failed three times before a
  brain outage and fails again on its first run after continues at four: it
  does not page a second time, and it sends a recovery notice when it passes.
- A self-heal's time is written when it starts, before the container restart
  or the Recovery Agent call. An attempt that never finishes still counts
  toward the cooldown, whether the cycle watchdog cancelled the cycle
  (`brain_cycle_timeout_seconds`, 240 s) or the brain restarted. The cooldown
  now runs from the start of one attempt to the start of the next. That is
  shorter than before by at most one attempt's length: a `docker restart` is
  capped at `brain_docker_restart_timeout_seconds` (90 s), after a `docker
inspect` capped at 10 s.
- A self-heal runs only for a probe in `health_probes.PROBES`, so a count left
  behind by a removed probe can't restart anything.
  `tests/unit/brain/test_probe_failure_state.py` also checks that every
  `REMEDIATIONS` entry names a probe in `PROBES`.

A database failure never stops a probe from running, paging or self-healing.
It only costs the restart protection:

- The table is read once per process. If that read fails, it is retried each
  cycle. Until it succeeds, counts start from zero and no cooldown is known,
  which was the behaviour before. When the read does succeed, a count this
  process has already recorded wins over the row and is written back.
- A failed count write logs a warning and is retried with the probe's next
  result. A stale count matters: after a restart it could self-heal a service
  that had recovered, or carry a new failure past the notice.
- A failed self-heal time write logs a warning. It matters only if the brain
  restarts before that cooldown ends.
- A row that doesn't parse is ignored. A self-heal time in the future counts
  as now.

## Container health watch — unhealthy is not exited

Docker's restart policy acts when a container's main process **exits**. A
process that is alive but failing its own `HEALTHCHECK` gets marked `unhealthy`
and is otherwise left alone. On 2026-09-24 speaches wedged at 13:19: a
VRAM-reclaim call to its model-unload API deadlocked its Whisper manager (see
[the VRAM gate doc](../architecture/video-render-vram-gate.md)). Its `/health`
kept answering, so its healthcheck only started failing at 16:14, and it stayed
wedged until a manual restart at 18:48. Every render from 13:19 on shipped
without burned-in captions, and nothing restarted it or paged.
`docker restart poindexter-speaches` fixed it in seconds.

The watch below sees what a healthcheck sees and no more. That day it would
have restarted speaches at about 16:25, not 13:30. The deadlock itself is fixed
at its cause. The watch is the backstop for the next wedge, and it is only as
quick as the container's own healthcheck. A wedge that leaves `/health`
answering is caught late or not at all.

`poindexter/brain/container_health_watch.py` detects that state. Every cycle it
reads each running `poindexter-*` container's health from the summary that the
restart-loop probe's `inspect_stack_containers()` builds:

| Container state                                                                                                           | What the probe does                                                                                                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `unhealthy` for at least `container_health_alert_after_minutes` (default 10, measured as failing streak × check interval) | Opens an episode and writes a firing `container_unhealthy` row: fingerprint `container_health_watch:<name>`, severity `warning`, the last log lines, label `remediation=rules_only`. |
| still `unhealthy`, episode open                                                                                           | Fires again every cycle, with no threshold. The dispatcher collapses the repeats into one page, and the firefighter's verify step reads them.                                        |
| `starting` (start period, e.g. just restarted)                                                                            | Nothing. The episode stays open.                                                                                                                                                     |
| `healthy` after an episode                                                                                                | Writes a resolved row that says whether the container was restarted in between (its `StartedAt` moved).                                                                              |
| no healthcheck                                                                                                            | Ignored.                                                                                                                                                                             |
| stopped (`exited`, `created`, ...), whatever its last health status                                                       | Ignored. Docker keeps a stopped container's last status, and the parked voice containers have read `unhealthy` since July. Exits belong to the restart-loop probe.                   |

**Blind until 2026-09-28 (Glad-Labs/poindexter#1092).** The probe read raw
`docker inspect` fields (`State.Health.Status`, `FailingStreak`), but in
production it received the summary dicts from `inspect_stack_containers()`. So
every container looked as if it had no healthcheck. On that day it could read 0
of the 45 health statuses there were, `alert_events` had never held a
`container_unhealthy` row, and none of the rules below had ever run. Its tests
passed because they gave the probe raw-shaped dicts directly. A seam test now
drives the real docker parsing. The absence of `container_unhealthy` rows before
that date tells you nothing.

**The probe restarts nothing; a firefighter rule does.** Some containers are
safe to bounce, such as a stateless sidecar. Others are not: a GPU renderer
mid-job, the worker mid-render, a database. So each container that is safe gets
its own `restart_container` rule matched on the fingerprint. That gives it the
circuit breaker, the global rate cap, the never-restart denylist, audit rows and
verify-then-page:

```bash
for c in speaches chatterbox rife stable-audio; do
  poindexter firefighter rule add \
    --action restart_container \
    --match "^container_health_watch:poindexter-$c\|" \
    --param container=poindexter-$c \
    --verify-after 900 \
    --description "Restart $c after 10+ min unhealthy (container health watch)."
done
```

- `--verify-after 900`. The probe runs on the 5-minute brain cycle, and a
  sidecar that comes back from a restart still broken reads `unhealthy` again
  only after its start period plus retries × interval (speaches: 2 min + 5 × 30 s).
  The global 120 s default would judge the restart "resolved" before the probe
  could report otherwise.
- The regex is anchored on the fingerprint plus the `|` the dispatcher appends
  before the severity, so `poindexter-rife` cannot match a container named
  `poindexter-rife-something`.
- Those four were chosen from data. In the 15 days of Prometheus
  `container_health_state` history before this shipped, none of them read
  unhealthy for 5 minutes or more outside the speaches wedge itself.

**A container with no rule pages instead.** The `remediation=rules_only` label
keeps the LLM long-tail from choosing a restart for it (see Safety guardrails),
because this alert covers the containers where a blind bounce kills work in
progress.

**Per-container thresholds.** `container_health_alert_after_overrides` takes
`name=minutes,...` and is empty by default. It shipped as
`poindexter-image-gen-server=30`: image-gen ran inference and model loads on its
event loop, so `/health` could not answer while it worked, and in the same 15
days it read unhealthy 13 times, for 8 to 22 minutes each. On 2026-09-25 its
GPU work moved to worker threads behind a lock (glad-labs-stack#4021), its
healthcheck stayed green through a live cold load and back-to-back renders, and
the override was retired. Reach for an override only for a container whose
healthcheck fails while it works. The better fix is the one image-gen got:
serve `/health` off the work.

**One restart per episode, not one per dedup window.** A sidecar that wedges
again after a verified restart is restarted again. The dispatcher treats the
recurrence as a new episode even inside `alert_repeat_suppress_window_minutes`
(see [Episodes](#episodes--one-look-per-recurrence-not-per-dedup-window)). The
same happens after a restart that did not hold, once this probe's resolved row
shows the container recovered, by hand or on its own. Each restart counts toward
the rule's circuit breaker, so a container that keeps wedging ends in a page.
With the default breaker (3 per 60 minutes) that only happens if it comes back
within about 20 minutes of each restart. Size the window to the recurrence you
want to hear about. Before 2026-09-25 the second wedge was only a suppressed
repeat. The probe's re-firing kept the dedup window open, so the container
stayed wedged until someone noticed. The same limit applied to every other
firefighter rule.

## Docker port-forward recovery — restart vs alert-only

`docker_port_forward_probe` detects the Windows Docker Desktop / WSL2 NAT
host-port wedge — `host.docker.internal:<port>` is dead while the container is
healthy on the internal bridge — and recovers it. **The recovery action is not
a constant.** A `docker restart` re-spawns a stuck _per-container_ wslrelay
forward (the 2026-04-29 HTTP-sidecar incident), but it **cannot** fix a wedge
that lives in Docker Desktop's _host-side_ port proxy, and restarting a database
container severs every internal consumer's live connection.

That distinction was learned the hard way on **2026-06-29**: the host
port-publish subsystem broadly degraded (`:5433`, `:8002`, `:3000` all wedged);
the probe restarted `poindexter-postgres-local` 4+ times, every post-restart
re-probe still failed, and the connection churn hung the brain daemon and took
the alert plane down for ~45 min. (This falsified the 2026-06-21 design's
"restarting the shared DB is harmless" assumption.) So the probe now picks its
remedy per situation:

- **`recovery_action` per watch entry** (`"restart"` | `"alert_only"`). HTTP
  entries default to `restart`; database entries (`probe_type=postgres`) default
  to `alert_only` — the wedge is **detected but never restarted**. Instead the
  probe writes a `docker_port_forward_restart_skipped` `alert_events` row
  (`reason=db_recovery_policy`) and pages the operator with the only fix that
  works: clear the host proxy (restart Docker Desktop, or `wsl --shutdown` then
  relaunch). The default follows the structured `probe_type` field, not a
  container name, and an operator can override it per entry in
  `docker_port_forward_watch_list`.
- **Adaptive give-up** for `restart` entries. If a restart is accepted but the
  external re-probe still fails, the failure is counted; after
  `docker_port_forward_max_failed_recoveries_before_alert_only` (default **1**)
  consecutive failed recoveries the container switches to alert-only for
  `docker_port_forward_alert_only_backoff_minutes` (default **60**) instead of
  burning the restart cap on a remedy already proven ineffective. This is what
  protects HTTP entries (`:8002`, `:3000`) from the same host-side wedge. A
  healthy or successfully-recovered cycle resets the counter and clears the
  backoff (`reason=restart_ineffective_backoff` while it holds).

The rolling restart cap (3 per 60 min) still applies to the case it was built
for: a **flapping** forward that a restart genuinely recovers each cycle but
which keeps re-wedging.

**Loopback-only publishes are not probed externally.** Since 2026-10-05
`postgres-local` is published on `127.0.0.1` (`POSTGRES_BIND_ADDR`), which is
unreachable from any container by design. The probe reads the binding from
`docker inspect`. When every binding of the watched port is loopback, it checks
the internal side only and reports `loopback_only`, or `service_down` if that
fails. An all-interfaces or mixed publish, or a binding it couldn't read, is
probed as before.

### The SCRAM-corruption blind spot — a second, real-auth tier

The `probe_type=postgres` reachability check is a **credential-free
SSLRequest** — one round trip, matching exactly what a real client's first
wire step does, then close. That is deliberately cheap, but it has a real
limitation: it cannot see a degraded host-port proxy that passes a **short**
exchange cleanly while corrupting a **longer, multi-round-trip** one. SCRAM
auth is exactly that — several round trips of challenge/response — so a proxy
in this state answers the SSLRequest probe healthy while a real client's
login raises a genuine `asyncpg.InvalidPasswordError`, even though the
configured password is correct and unchanged.

This was confirmed live on **2026-07-13**: during a systemic multi-port
wedge, six HTTP-type watched ports auto-recovered (`docker_port_forward_recovered`
rows exist for each), but `postgres-local`/5433 sat wedged the entire time
with **zero** `docker_port_forward_*` audit rows — the probe reported it
healthy while host-side scripts using `resolve_database_url()` failed hard
with `InvalidPasswordError`.

The fix is a second, still-lightweight tier: once the SSLRequest check
reports both internal and external healthy for a `probe_type=postgres`
entry, the probe attempts **one real `asyncpg.connect()`** against the
external host-published port, using the SAME credentials the brain's own
pool resolves via `resolve_database_url()` (host/port swapped to the
external target — user/password/database are shared between the internal
compose-network path and the external host-published path to the same
Postgres instance). Only `InvalidPasswordError` counts as the wedge signal;
any other failure (refused, timeout, DNS) is already the plain-reachability
signal the SSLRequest tier covers, so it's left alone.

Detected → escalates via the exact same `alert_only`, no-restart path as
every other DB wedge signature (`reason=scram_corruption`) — **regardless**
of the entry's own `recovery_action`, since a restart was never a valid
remedy for a host-side auth-handshake corruption in the first place.

- `docker_port_forward_pg_auth_check_enabled` (default **true**) — toggles
  this tier independently of the base probe.
- `docker_port_forward_pg_auth_timeout_seconds` (default **5**) — timeout for
  the real-auth connection attempt (slightly above the base
  `probe_timeout_seconds` since a real handshake is several round trips, not
  one).

## The watchdog's own liveness — cycle timeout + DB command timeout

The 2026-06-29 incident had a second half. The probe restarting the shared DB
was one failure; the other was that **the brain daemon then hung**. `run_cycle`
issued a query against the now-wedged Docker host-port proxy and the `await`
never returned — the daemon's single asyncio thread parked in `epoll_wait` for
~37 min. The main loop's `try/except` only catches **exceptions**; a hang raises
nothing, so the cycle never failed, the `brain.cycle_heartbeat` went stale, and
the only alert that fired was the out-of-band `BrainDeliveryDeadMansSwitch`
(Alertmanager-native, independent of the brain's own — also dark — dispatch
loop). A watchdog that can silently stop watching is the worst failure mode it
has, so the cycle now has two guards that convert a hang into a fast, accounted
failure:

- **Per-query `command_timeout` on the asyncpg pool**
  (`_create_brain_pool`). asyncpg's own **client-side** timer, so it fires even
  when the wedged proxy means the server never even sees the query — the exact
  2026-06-29 mechanism (a server-side Postgres `statement_timeout` would not,
  because the statement never arrives). Set by the
  `BRAIN_DB_COMMAND_TIMEOUT_SECONDS` env var (default **60s**). It is an
  env/constant, **not** an `app_settings` row, because the pool is created
  before settings can be read — same bootstrap tier as the database URL itself.
- **Server-side `statement_timeout` on every connection** (`_create_brain_pool`,
  `BRAIN_DB_STATEMENT_TIMEOUT_MS`, default **60000 ms**). The complement to
  `command_timeout`: it does **not** help the 2026-06-29 wedged-proxy case (the
  statement never reaches Postgres, exactly as noted above), but it bounds the
  _orthogonal_ failure — a query that **does** reach Postgres and then runs long
  (a lock wait, a runaway seq scan). Postgres cancels it server-side, freeing
  the backend rather than leaving `command_timeout` to merely abandon the
  client's wait. Same bootstrap tier (env/constant), set before settings load.
- **Whole-cycle ceiling** (`_run_cycle_with_watchdog`). `run_cycle` is wrapped
  in `asyncio.wait_for(..., timeout=cycle_timeout)`; a cycle that blows past the
  ceiling is **cancelled** (freeing the thread) and raises `TimeoutError`. This
  backstops any non-DB stuck `await` too. The ceiling is DB-tunable via
  `app_settings.brain_cycle_timeout_seconds` (default **240s**) — read at the
  top of each loop, so once settings are live an operator can retune it without
  a restart; it falls back to the `BRAIN_CYCLE_TIMEOUT_DEFAULT_SECONDS` constant
  if the read itself fails (and that read is, in turn, bounded by the pool's
  `command_timeout`). Generously above the normal sub-2-minute cycle so it only
  fires on a genuine hang, and below the 300s `CYCLE_SECONDS` interval so a hung
  cycle is abandoned before the next one is due.

A timed-out cycle is counted exactly like a raised one: the daemon stays
responsive, loops back round, and **retries next cycle** — so it self-recovers
the moment the wedge clears. If the hang is persistent, the same
`CYCLE_FAILURE_ALERT_THRESHOLD` (3 in a row) escalation that covers a
repeatedly-**raising** cycle pages the operator, and it pages through the
**stdlib `operator_notifier` failsafe** (`_page_operator_failsafe`, env-token
based) rather than the DB-backed `notify()` path — because a wedged DB is
exactly when that path can reach no one. The dead-man's switch remains the
ultimate backstop, but it should now never be the **only** thing that fires:
the brain notices its own stuck cycle first.

### The `brain.cycle_heartbeat` is independent of the cycle

The cycle watchdog stops a hang from lasting forever, but a window remained:
`brain.cycle_heartbeat` — the row whose freshness drives the
`BrainDeliveryDeadMansSwitch` — was written only at the **end** of `run_cycle`. A
cycle cancelled by the watchdog never reached that write, so a _repeatedly_
hanging cycle could still let the row go stale and trip the switch even though
the daemon's loop was alive and recovering each time.

A dedicated **`heartbeat_loop`** task now refreshes that row (and the file
heartbeat the Docker healthcheck reads) on its own cadence —
`app_settings.brain_heartbeat_interval_seconds`, default **60s**, comfortably
under the switch's 900s stale threshold — regardless of cycle progress. This
re-points both the dead-man's switch and the container healthcheck at the right
question: _is the daemon's event loop alive?_ rather than _did the last full
cycle finish?_ A genuine total freeze stops `heartbeat_loop` too, so both
signals still fire on a real outage; a recoverable cycle hang no longer
masquerades as a dead brain. The loop runs alongside `alert_dispatch_loop` and
is restarted by the same death-watch (`_alert_dispatch_died`) if it ever exits.
The death-watch ignores a loop that stopped because the shutdown event is set:
the loops return the moment a container stop arrives, while the main loop is
still finishing its cycle and runs the watch at the end of it. Until 2026-12-21
every deploy that recreated the brain mid-cycle paged "loop died … Last error:
None" for the dispatch, heartbeat and service-restart loops.
Its cadence + hang-dump config are read **once at startup** — re-reading them on
the one loop that must survive a wedged DB would re-introduce a DB dependency on
the liveness path. The end-of-cycle write still happens too, carrying the full
probe stats (`kind="cycle"` vs the loop's `kind="liveness"`). Its
`probes_failed` is the number of `"issue"` entries in the same row's
`probe_status`, tallied after the last probe has run; the "Cycle complete"
`brain_decisions` row and the `=== Cycle end: … N probes (M failed) ===` log
line use the same tally. (Before 2026-09-28 the tally ran straight after
`run_health_probes`, so a failing gated probe was missing from all three
counts.) The file heartbeat carries `ts` / `iso` / `pid` only; its readers ask
whether the daemon is alive, not how the cycle went.

### Diagnosing a total freeze — faulthandler + py-spy

The cycle watchdog can only fire while the event loop still runs:
`asyncio.wait_for` delivers its `TimeoutError` _through_ the loop. A **sync
C-level hang** (a blocking call in a C extension that ignores cancellation)
freezes the single thread outright, so neither the watchdog nor `command_timeout`
can fire. Two out-of-loop diagnostics cover that last tier:

- **`faulthandler` (in-process).** `heartbeat_loop` re-arms
  `faulthandler.dump_traceback_later(...)` each tick from a separate C thread
  that fires even when the event loop is frozen. A normal tick re-arms (resets)
  the timer before it expires; only a tick that stalls past
  `app_settings.brain_hang_dump_seconds` (default **300s**, set _above_ the 240s
  cycle ceiling so recoverable hangs never trip it) lets it fire — dumping every
  thread's traceback to stderr → Loki, so the post-mortem shows the exact stuck
  frame instead of a silent ~37-min gap. Mirrors the worker's
  `worker_hang_dump_seconds` guard; `0` disables it.
- **`py-spy` (live, external).** The brain image bakes the `py-spy` CLI and the
  brain service is granted `CAP_SYS_PTRACE`, so a frozen-but-alive daemon can be
  sampled on demand without restarting it:

  ```bash
  docker exec poindexter-brain-daemon py-spy dump --pid 1
  ```

  This prints the native + Python stack of the wedged thread immediately —
  useful when the freeze is ongoing and you'd rather not wait for the
  faulthandler ceiling. (Host `kernel.yama.ptrace_scope` can still gate
  attachment; the capability is the in-container prerequisite.)

## Compose-drift host-recover

`compose_drift_probe` detects drift between `docker-compose.local.yml` and the
running containers (missing mounts / env / ports, changed image tag). On a
containerised brain it heals the drift through the host Recovery Agent:

1. Drift detected → per-service `audit_log` rows (always, for visibility).
2. If `compose_drift_host_recover_enabled` (default **true**) and the agent
   URL/token are configured and the rolling cap isn't exceeded:
   POST `{"service": "compose-reapply"}` → the agent runs `start-stack.sh up -d
--no-build` on the host, recreating only the config-hash-changed (drifted)
   services and leaving healthy containers (postgres, the brain) alone.
3. A successful dispatch is audit-logged, **not** paged. The next 5-min cycle
   re-probes: cleared → done; still drifted → another capped attempt.
4. **Cap reached** (`compose_drift_host_recover_cap_per_window` in
   `compose_drift_host_recover_window_minutes`) → critical page: the drift
   persists despite repeated reapplies, so a human is needed.
5. **POST failed** (agent down) → warning page: the recovery path itself is
   broken.
6. **Paging is deduped** — the cap-reached/POST-failed page only fires when the
   drifted-service set changes or an hour has passed since the last page
   (mirrors the notify-only path below). The per-cycle `audit_log` row from
   step 1 keeps recording every cycle regardless, so the Findings dashboard
   still shows the full timeline; only the Telegram/Discord page is throttled.
   Before this (fixed 2026-07-12), an unchanged persisting drift re-paged
   critical on every 5-min cycle indefinitely — one stuck service paged 15
   times in ~90 minutes.

**Opt-in services are exempt from the missing-container check.** Two classes of
service are legitimately not running, so a missing container for them is never
drift (drift in their _other_ fields — mounts/env/ports/image — is still flagged
when they **are** up):

- **On-demand** services listed in `compose_drift_on_demand_services` (CSV,
  default `wan-server,image-gen-server`) — GPU-heavy backends the worker starts per
  job and lets exit.
- **Profile-gated** services whose compose `profiles:` were not active when
  the stack was launched. The probe reads that list from `COMPOSE_PROFILES`
  in the brain's environment: `start-stack.sh` exports bootstrap.toml's
  `compose_profiles` under that name and `docker-compose.local.yml` passes it
  to brain-daemon, so the watch list is always the list compose actually
  started. To watch (and heal) another profile, add it to `compose_profiles`
  and re-run `start-stack.sh`. That also recreates the brain with the new list.
  `compose_drift_active_profiles` (CSV, default empty) is only a fallback for
  a brain started without the env var; empty means every profiled service is
  treated as inactive (no false pages out of the box). Incident 2026-09-21:
  before the env var, that setting said `ci-runner,operator` while the stack
  ran six profiles, so crashes in postiz, gpu-exporter, nut-exporter and
  chatterbox were never detected or healed.

**A container compose has created but never started is not drift — for a
while.** `docker compose up` creates every service first and starts each one
only once its `depends_on: condition: service_healthy` dependencies are
healthy, so on a cold start most of the stack sits in `created` for minutes. A
never-started `created` container younger than
`compose_drift_created_grace_minutes` (default 15) is treated as compose
mid-`up` and left alone; past the window it is stuck (an `up` killed mid-way)
and is recovered like any stopped container. A container that ran before and
now sits `created` or `exited` is drift immediately. Incident 2026-09-28
(quickstart-e2e, a fresh install on a clean runner): the brain's first cycle,
10 seconds after it came up, read six such services as "stopped" and
recreated them from inside its own container.

**Recovery touches only the drifted services** (`docker compose up
--no-deps`). Without `--no-deps`, compose also converges their dependencies,
and from inside the brain container it renders them with the brain's
environment rather than the host's (`HOME`, the `USERPROFILE`-derived mounts),
so their config hash differs and compose recreates them. In the same incident
that recreated `brain-daemon` itself: SIGKILL (exit 137) mid-command, and the
outer `up` of the fresh install failed with "dependency failed to start".
A drifted dependency is listed in its own right, so nothing that needs
recovery is lost.

This is separate from `compose_drift_auto_recover_enabled` — the brain's _own_
`docker compose up`, seeded `true` by the baseline — which **stays off** on a
Windows host because it mangles the `C:\` binds (see the detector/actor split
above).

## Host scheduled-work liveness (systemd)

Two generations here. The first was a `scheduled_tasks` probe
(`poindexter/brain/health_probes.py`) that watched the host's **Windows** Task Scheduler
entries by asking the Recovery Agent's `GET /tasks` endpoint, since the
containerised brain could not see the host scheduler itself. It was retired
2026-08-08: the host has run Pop!_OS since the July migration, **systemd timers
replaced Task Scheduler**, and the probe, its `scheduled_tasks_probe_watch_tasks`
setting, and the agent's Windows-only `/tasks` endpoint were all pointed at a
surface that no longer existed. It never fired falsely — the fail-open branch
kept it advisory once `mcp_http_probe_recovery_url` went empty — but a probe
that cannot fail is not coverage.

**The replacement is not another probe.** `node_exporter`'s systemd collector
was already enabled and scraping the host (`job="node"`,
`host.docker.internal:9100`, ~1240 series), so the whole premise of the old
design — the brain must ask something else to see the host scheduler — was
already obsolete. Closing the gap was wiring, not new machinery:

| Signal                         | Where                                                                                                                                    |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `PoindexterSystemdUnitFailed`  | `services/prometheus_rule_builder.py` `DEFAULT_RULES` — any `poindexter-*` unit `failed` for 15m, warning                                |
| `PoindexterSystemdTimerStale`  | same — a `poindexter-*` timer whose last trigger is older than `prometheus.threshold.systemd_timer_stale_seconds` (default 10d), warning |
| "Host systemd units" panel row | System Health dashboard — failed count, armed-timer count, oldest trigger, and a per-unit state + last-trigger table                     |

Both rules key on `name=~"poindexter.*"`, which covers the ops-session fleet
(`poindexter-session@*`), the deploy / watchdog / backup timers, and the
long-running `poindexter-mcp-http` and `poindexter-gpu-scraper` services. A host
with none of them has no matching series, so both are naturally inert — no
expected-count threshold to configure.

**Known limitation, stated so nobody over-trusts it.** `PoindexterSystemdTimerStale`
is a _"this timer is dead"_ backstop, not a per-cadence SLO. The
`poindexter-*` timers span every-10-minutes (`deploy-sync`) to weekly
(`triage-sweep`, Mon 07:00), and node_exporter exposes only
`node_systemd_timer_last_trigger_seconds` — there is no next-elapse series to
derive a per-unit window from. A single threshold must therefore clear the
slowest declared cadence, so a **daily** timer that silently stops is not
reported by that alert for 10 days. `PoindexterSystemdUnitFailed` covers the
common case (the unit errored); the stale rule covers "disabled, masked, or
never re-enabled after a reinstall". Per-cadence freshness would need the
declared schedule from `scripts/linux/install-session-timers.sh` rendered into
per-unit rules — worth doing if a quiet daily timer ever actually bites.

Note the `.service` sibling of a timer reads `active=0` between runs. That is
normal for a `oneshot`, not a fault — the panel descriptions say so, because it
is the obvious thing to misread on this row.

## Prefect flow-run zombie reclaim (concurrency-slot wedge)

The `content-generation` deployment runs on `content-pool` at
**`concurrency_limit=1`** (one gemma draft at a time — the single-GPU VRAM
budget). One non-terminal flow run holds the only slot, so if a run gets stuck
in a non-terminal state the pipeline **silently halts**: pending tasks exist,
the worker is ONLINE and heartbeating, but nothing dispatches while cron-queued
runs pile up SCHEDULED behind the held slot.

`poindexter/brain/prefect_stuck_flow_probe.py` is the working reclaim path. Every brain
cycle it queries Prefect for `content_generation` runs in the watched states and
force-terminalizes genuine zombies so the slot frees:

| Held state   | "stuck" when…                                                                                                      | Reclaim action         | Threshold setting                                                                              |
| ------------ | ------------------------------------------------------------------------------------------------------------------ | ---------------------- | ---------------------------------------------------------------------------------------------- |
| `RUNNING`    | no graph-node progress (`pipeline_tasks.last_progress_at`) for `progress_stall_minutes`; NULL heartbeat → flat age | request **CANCELLING** | `prefect_stuck_flow_progress_stall_minutes` (20) / `prefect_stuck_flow_threshold_minutes` (30) |
| `PENDING`    | stranded (worker died between claim and fork) past the PENDING threshold                                           | force **CRASHED**      | `prefect_stuck_flow_pending_threshold_minutes` (5)                                             |
| `CANCELLING` | cancel requested but worker/process already dead, so `CANCELLING → CANCELLED` never completes, past the threshold  | force **CANCELLED**    | `prefect_stuck_flow_cancelling_threshold_minutes` (10)                                         |

All three are gated by the single `prefect_stuck_flow_auto_crash` master switch
(default `true`); set it `false` for page-only. The probe also pages a distinct
`probe.prefect_queue_backlog_detected` signal when overdue SCHEDULED runs pile
up past `prefect_stuck_flow_queue_depth_threshold` **and** the slot-holder is not
progressing — the backlog symptom of a genuinely held slot.

**A run waiting for the GPU on purpose is not stuck (2026-12-23).** With
`gpu_external_workload_wait_enabled` on, `gpu.lock` pauses a run while something
outside the stack (a game) uses the render card. No graph node starts during the
pause, so `last_progress_at` stood still and the probe read a healthy run as
wedged. A news Short went through that twice in one evening:

| Time (UTC) | What happened                                                                          |
| ---------- | -------------------------------------------------------------------------------------- |
| 19:55:24   | Script, narration and captions done; the render pauses for the game                    |
| 20:15:45   | The probe cancels the live run: no node progress for 21 min                            |
| 20:46:04   | The stale sweep resets the task and clears its checkpoint (`retry_count` 1)            |
| 20:47:47   | The re-run has paid for the script and narration again, and pauses for the game        |
| 21:12:16   | The probe cancels it again                                                             |
| 21:44:04   | The sweep resets it again (`retry_count` 2 of 3); the next attempt finds the card free |

The sweep was right both times: it reads `pipeline_tasks.updated_at`, which the
run's heartbeat refreshes every `live_activity_heartbeat_seconds` for as long as
the process lives, pause included. It reset a run that was already dead, 30
minutes (`content_flow_stale_inprogress_minutes`) after the probe had killed it.

So the heartbeat now also stamps `last_progress_at`, but only while that run
itself is inside the outside-workload wait (`gpu_scheduler.watch_external_pause`).
The two signals keep their meaning:

| Run state                      | `updated_at` | `last_progress_at` | Result                                         |
| ------------------------------ | ------------ | ------------------ | ---------------------------------------------- |
| Paused for an outside workload | fresh        | fresh              | Left alone; resumes when the card is free      |
| Hung on anything else          | fresh        | stale              | The probe cancels it, then the sweep resets it |
| Process dead                   | stale        | stale              | The sweep resets it                            |

One task's pause never vouches for another task in the same process. A pause
longer than `gpu_external_pause_alert_minutes` (120; `0` = never) raises the
`gpu_external_pause_long` finding (Discord), again for each further multiple, and
the task is still not reset. While it waits it holds the only content slot, so
nothing else dispatches. To hand the card to a game for a known window, use
[game mode](game-mode.md) instead: it refuses new GPU work rather than parking a
run.

**Why CANCELLING was added (2026-07-07).** A host/WSL/power event left two runs
wedged in `CANCELLING` (`qualified-corgi` 62 min, `inscrutable-gharial` 28 min).
A graceful `prefect flow-run cancel` on a run whose process is already dead
transitions it to CANCELLING but can never complete the kill-confirm to
CANCELLED — so it holds the slot forever. The RUNNING/PENDING-only scan was
blind to it: the probe kept paging the backlog symptom (03:19, 04:07) but could
not free the slot, and the pipeline stayed halted ~2h until an operator
force-cancelled. The fix teaches the probe to force-CANCELLED a stuck CANCELLING
run — the analogue of the RUNNING force-CRASHED path.

**A brand-new run is not judged by a dead run's task (2026-12-23).** A run that
dies leaves its task `in_progress` until the stale sweep, 30 minutes later
(`content_flow_stale_inprogress_minutes`). The next run has claimed nothing yet,
so the probe finds no heartbeat of its own (`content_flow_run_id`) and falls back
to the `in_progress` row, which is the leftover. It used to take that row's stall
at face value: `steel-chital` was cancelled in the second it started, for "no
graph-node progress for 31m". From 2026-06-24 to 2026-12-23 the audit log holds
36 runs stopped for a stall longer than their own age, out of 228 RUNNING flags;
30 of them came right after another run had been flagged. A stall read through
the fallback now counts for no longer than the run has existed, so a run gets the full
`prefect_stuck_flow_progress_stall_minutes` to claim something. One that never
does is still cancelled, and a stall on the run's own task is unchanged.

**Prefect-native backstop (considered, deliberately not pursued).** Prefect 3.7's
`Foreman` service only marks _workers_ offline on stale _worker_ heartbeats — it
never crashes a flow run — so there is no built-in flow-run zombie-crash to "turn
on". A Prefect Automation on a `prefect.flow-run.heartbeat`-absence trigger could
crash a stale _RUNNING_ run brain-independently, but it would be **redundant**:
the brain probe above already reclaims RUNNING zombies, and a heartbeat automation
would not catch the _CANCELLING_ wedge that actually caused the 2026-07-07 incident
(a cancelling run isn't emitting progressing heartbeats to go stale). The one
scenario a native backstop helps — the brain being down — is already paged loudly
by the deadmans-switch on `brain.cycle_heartbeat`. So the brain probe is the sole,
sufficient reclaim path. See `project_prefect_concurrency_zombie_stall` for the
full incident write-up.

## Data-feed freshness — an unusable feed list pages

`poindexter/brain/data_freshness_probe.py` watches each feed in
`app_settings.data_freshness_feeds` and emits an edge-triggered
`data_feed_stale` finding when a feed's newest row is older than its
`threshold_minutes`. It runs on every brain cycle.

Only two values are quiet. An empty value means the built-in feeds
(`cost_logs`, `gpu_metrics`, `atom_runs`, `page_views`: the list
`settings_defaults.py` seeds), and `[]` means no feed. Anything else the probe
cannot use as written reports `ok=False` and pages once per episode
(`brain/failure_episode.py`). The episode is kept at attribute
`failure_episode:_config` under the `data_freshness_probe` entity, apart from
the per-feed state rows, so no feed name can collide with it:

| What is wrong                                                                                                                                         | What the probe watches meanwhile |
| ----------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------- |
| Not valid JSON, or JSON that is not a list                                                                                                            | The built-in feeds               |
| An entry it has to ignore (see below)                                                                                                                 | The other entries                |
| A feed Postgres rejects as written: SQLSTATE class 42, e.g. a table or column that does not exist, a column that is not a timestamp, or no permission | The other entries                |
| Nothing in the list can be checked                                                                                                                    | The built-in feeds               |

An entry is ignored when it:

- is not an object, or has no name;
- has a `table`, `column` or `filter_column` that is not a lowercase SQL identifier;
- has a `filter_column` without a `filter_value`, or the reverse;
- has a `threshold_minutes` that is not a whole number above 0;
- reuses a name an earlier entry already has.

The page names each entry and why, five at most (the brain log has them all),
and gives the fix: `poindexter settings set data_freshness_feeds '<json>'`,
which replaces the whole list. It pages again when:

- the problem changes, meaning an edit moves the JSON error, changes an
  entry, or leaves no entry that can be checked;
- the last page reached no channel;
- `data_freshness_config_failure_repage_hours` (24) pass.

An edit that leaves the problem as it was is not news. One info note follows
when the list is usable again. A transient query failure (a dropped
connection, a statement timeout) is not a config problem: the feed is "not
assessed" that cycle, and the failure is logged.

Because the probe runs every cycle, an unchanged problem is recorded again
only every `data_freshness_config_recheck_minutes` (60). Recording means the
WARNING, a `probe.data_freshness_config_failed` audit row, and the reminder
and undelivered-page checks. The check reads the episode's `last_attempt_at`,
which `failure_episode` stamps on every recorded failure. A new or changed
problem is recorded at once, and every cycle still reports it.

Until 2026-09-28 none of this paged:

- a bad entry was dropped with a WARNING every five minutes;
- a list with no valid entry watched nothing and reported "0 feed(s) checked;
  all fresh";
- two entries with one name flapped a finding every cycle;
- an `Infinity` threshold crashed the probe every cycle;
- a `filter_column` with no value watched the whole table;
- a misspelled table stayed "not assessed" forever.

The scheduled-CI watchdog pages an unusable `scheduled_workflows` the same
way. The two share `poindexter/brain/config_value.py`.

Is the feed list failing right now?

```sql
SELECT value FROM brain_knowledge
 WHERE entity = 'data_freshness_probe' AND attribute = 'failure_episode:_config';
```

## Settings reference

| Setting                                                       | Default                                    | Meaning                                                                                                                                                                                           |
| ------------------------------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `brain_restart_consecutive_failures`                          | `2`                                        | Consecutive hard-down monitor cycles before `monitor_services` auto-restarts a local service (degraded never restarts).                                                                           |
| `brain_docker_restart_timeout_seconds`                        | `90`                                       | Timeout for every brain `docker restart`, all via `docker_utils.restart_container` (monitor, firefighter, console, self-heal, probes). Must exceed the longest `stop_grace_period` (worker 75 s). |
| `brain_docker_restart_min_uptime_seconds`                     | `120`                                      | Minimum uptime before the brain restarts a container again. A younger one comes back `RESTART_RECENTLY_STARTED`, unless an operator forced the restart from the console. `0` turns it off.        |
| `compose_drift_host_recover_enabled`                          | `true`                                     | Auto-heal compose drift via the host agent.                                                                                                                                                       |
| `compose_drift_host_recover_cap_per_window`                   | `3`                                        | Max reapplies before escalating to a page.                                                                                                                                                        |
| `compose_drift_host_recover_window_minutes`                   | `60`                                       | The rolling window for the cap.                                                                                                                                                                   |
| `compose_drift_on_demand_services`                            | `wan-server,image-gen-server`              | CSV of services started on demand — exempt from the missing-container check.                                                                                                                      |
| `compose_drift_active_profiles`                               | (empty)                                    | Fallback when the brain has no `COMPOSE_PROFILES` env var. CSV of active compose `profiles:`; services behind an unlisted profile are exempt from the missing-container check.                    |
| `compose_drift_auto_recover_enabled`                          | `true` (baseline seed)                     | Brain-side `docker compose up` — keep OFF on Windows hosts.                                                                                                                                       |
| `compose_drift_created_grace_minutes`                         | `15`                                       | How long a never-started `created` container counts as compose mid-`up` rather than drift.                                                                                                        |
| `mcp_http_probe_recovery_url`                                 | (empty)                                    | Recovery Agent endpoint, e.g. `http://host.docker.internal:9841/recover`. Shared by all host-recover probes.                                                                                      |
| `mcp_http_probe_recovery_token`                               | secret                                     | Bearer token matching the agent's `poindexter_recovery_token`.                                                                                                                                    |
| `offsite_backup_watch_enabled`                                | `true`                                     | Backup-freshness probe.                                                                                                                                                                           |
| `auto_embed_watch_enabled`                                    | `true`                                     | Embedder-freshness probe.                                                                                                                                                                         |
| `docker_port_forward_max_failed_recoveries_before_alert_only` | `1`                                        | Consecutive failed recoveries before a `restart` entry switches to alert-only (adaptive give-up).                                                                                                 |
| `docker_port_forward_alert_only_backoff_minutes`              | `60`                                       | Minutes a container stays alert-only after the give-up trips, before one more restart is allowed.                                                                                                 |
| `docker_port_forward_pg_auth_check_enabled`                   | `true`                                     | Toggles the real-auth SCRAM-corruption tier for `probe_type=postgres` entries, independent of the base probe.                                                                                     |
| `docker_port_forward_pg_auth_timeout_seconds`                 | `5`                                        | Timeout for the real-auth `asyncpg.connect()` attempt (a few round trips, not one — set slightly above the base timeout).                                                                         |
| `container_health_watch_enabled`                              | `true`                                     | Container health watch: fire `container_unhealthy` while a container stays unhealthy.                                                                                                             |
| `container_health_alert_after_minutes`                        | `10`                                       | Minutes of consecutive failed healthchecks before a container's first `container_unhealthy` row.                                                                                                  |
| `container_health_alert_after_overrides`                      | `''` (none)                                | Per-container `name=minutes` thresholds for containers whose healthcheck fails while they work.                                                                                                   |
| `ops_firefighter_enabled`                                     | `true`                                     | Master switch for the deterministic firefighter. Off = every alert pages the old way.                                                                                                             |
| `ops_firefighter_max_attempts_per_window`                     | `3`                                        | Per-`(fingerprint, action)` circuit-breaker cap; a matched rule may override.                                                                                                                     |
| `ops_firefighter_window_minutes`                              | `60`                                       | Circuit-breaker rolling window (minutes); a matched rule may override.                                                                                                                            |
| `ops_firefighter_verify_after_seconds`                        | `120`                                      | Grace before the verify scan judges an action on a probe's alert resolved vs still-firing; a matched rule may override.                                                                           |
| `ops_firefighter_alertmanager_verify_after_seconds`           | `600`                                      | The same grace for an alert Alertmanager or Grafana delivered, which only a resolved notification proves fixed. Covers `for:` + `group_interval` for the live rules; a matched rule may override. |
| `ops_firefighter_max_actions_per_hour`                        | `10`                                       | Global cap on firefighter actions across all rules per hour.                                                                                                                                      |
| `ops_firefighter_action_allowlist`                            | (empty)                                    | CSV of allowed `action_name`s; empty = every registered action allowed.                                                                                                                           |
| `ops_firefighter_llm_longtail_enabled`                        | `true`                                     | Master switch for the LLM long-tail (un-ruled) path. Off = deterministic rules only.                                                                                                              |
| `ops_firefighter_model`                                       | `ollama/granite4.2:3b`                     | Local Ollama model the worker uses to pick an action for an un-ruled alert. Apache-2.0 and ~2.24 GB; a thinking model, made safe by the unconditional `think=False` on the call (see below).      |
| `ops_firefighter_min_repeats`                                 | `2`                                        | LLM path engages after an un-ruled alert repeats this many times…                                                                                                                                 |
| `ops_firefighter_min_age_minutes`                             | `10`                                       | …or has been firing this long (either signal qualifies). The alert is offered once per dedup run, on the repeat where it first qualifies.                                                         |
| `ops_firefighter_min_confidence`                              | `0.6`                                      | LLM selections below this confidence page instead of acting.                                                                                                                                      |
| `ops_firefighter_llm_exclude_regex`                           | `(?i)(ollama\|gpu\|vram\|cuda\|inference)` | Circular-dependency guard — alertnames matching this regex never take the LLM path.                                                                                                               |
| `ops_firefighter_llm_dry_run`                                 | `true`                                     | The LLM long-tail records each pick (`remediation_dry_run` in `audit_log`) instead of running it. Set `false` to graduate it; see Graduating the long-tail.                                       |
| `ops_firefighter_llm_verify_intervals`                        | `2`                                        | An LLM action on a probe's alert is verified after this many of the alert's own re-fire intervals, never sooner than `ops_firefighter_verify_after_seconds`.                                      |
| `data_freshness_config_recheck_minutes`                       | `60`                                       | How often the data-freshness probe records an unchanged problem with `data_freshness_feeds` again (log line, audit row, reminder check). A new or changed problem is recorded at once.            |
| `data_freshness_config_failure_repage_hours`                  | `24`                                       | Reminder interval while `data_freshness_feeds` stays unusable. `0` = never.                                                                                                                       |

## Deploying the Recovery Agent

The agent is host-local. After changing `scripts/recovery-agent.py` / `.cmd`:

1. Copy them to the host (or re-point the "Poindexter Recovery Agent" Scheduled
   Task at the auto-synced deploy clone's copy so it updates on every sync).
2. Restart the Task; confirm `GET http://localhost:9841/healthz` → `200`.
3. Set `mcp_http_probe_recovery_url` +
   `mcp_http_probe_recovery_token` in `app_settings` if not already.
4. One-time: install the [own-liveness watchdog](#own-liveness-watchdog) —
   `.\scripts\recovery-agent-watchdog.ps1 -Install` from an elevated
   PowerShell prompt — so a crashed or wedged agent recovers within one 5-min
   cycle instead of waiting for next logon/reboot.

The brain probes are image-baked, so a probe code change needs an image rebuild,
not just a restart. The 10-min `deploy-checkout-sync.ps1` task does this
automatically — it rebuilds `brain-daemon` whenever a synced merge touches
`poindexter/brain/`, then recreates the container onto the fresh image (see
`docs/operations/ci-deploy-chain.md`). For an immediate manual deploy:
`docker compose build brain-daemon && docker compose up -d brain-daemon`.

## Audit notes & known limitations

A periodic audit confirms every probe and recovery action still targets a
reachable endpoint — especially after infrastructure changes (a moved host
port, a retired container). Three structural facts keep most targets correct;
three known gaps are tracked here.

### Why most probe targets survive host changes

- **`localize_url()`** (`poindexter/brain/docker_utils.py`) rewrites
  `localhost`/`127.0.0.1` → `host.docker.internal` at runtime, so a probe
  configured with a host-canonical URL reaches the host-published port from
  inside the container with no per-environment config.
- **Recovery actions key off container names** (`docker restart <name>`), not
  host ports, so a changed host-port publish never breaks a restart.
- **In-stack calls use compose service names** (`postgres:5432`,
  `prefect:4200`), independent of host-side port publishing.

The one place a stale host port can hide is the
`docker_port_forward_watch_list` setting, which carries explicit `host_port`
overrides — re-check that list after any host-port change.

### Known limitations

- **Operator-surface probing is host-routed and can false-positive on
  dual-stack services.** `operator_url_probe` reaches operator surfaces via
  `host.docker.internal`. A service published on both IPv4 (`0.0.0.0`) and IPv6
  (`[::]`) can have its IPv6 Docker proxy accept the TCP connection then drop it
  ("Server disconnected without sending a response") even when the service is
  healthy and reachable by its real in-network consumer (e.g. the trace store,
  Tempo, consumed through Grafana on the compose network). Treat a single such
  surface failing while its consumer works as a probe-path artifact, not an
  outage.
- **Operator-surface URLs drift when a backing container is retired.** Retiring
  or renaming a container leaves any operator-surface URL that named it stale,
  and the brain then pages "Operator surface unreachable" every cycle. When you
  retire a container, sweep the operator-surface URL settings in the same
  change.
