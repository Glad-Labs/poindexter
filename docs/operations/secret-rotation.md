# Secret Rotation Runbook

**Last reviewed:** 2026-12-25, against the secrets a live install holds and the code that reads them
**Audience:** the operator, rotating on schedule or in a hurry
**Host:** Linux with Docker Engine and systemd

Every secret in Poindexter has a rotation procedure. Most live in `app_settings` with `is_secret=true` and are encrypted at rest via `pgcrypto` — see [`src/cofounder_agent/poindexter/plugins/secrets.py`](../../src/cofounder_agent/poindexter/plugins/secrets.py) for how that works. A few cannot live there, because they are needed to reach or read the database: the database password, the encryption key and the containers' own passwords are in `~/.poindexter/bootstrap.toml`.

This runbook lists every known secret, where to obtain a fresh value, how to set the new value, and what to restart to pick it up.

---

## Scenarios this covers

- Routine 90-day rotation of API keys
- Emergency rotation after suspected compromise
- Re-seeding after the encryption key was lost (see [`disaster-recovery.md`](./disaster-recovery) CONFIG-2)
- Updating a third-party token that the provider expired / regenerated

For initial provisioning, see [`local-development-setup.md`](./local-development-setup). For incident triage, see [`incident-response.md`](./incident-response).

---

## Quick triage flowchart

```
What kind of rotation is this?

  Routine (calendar / proactive)
    -> Pick the secret, follow its procedure below.

  Forced by provider (key expired, vendor rotated)
    -> Same procedure but you don't get to control timing —
       the integration is already broken.

  Suspected compromise (logs show unexpected access, key leaked)
    -> Rotate ALL of: every OAuth client secret (via
       `poindexter auth migrate-*`), poindexter_secret_key (it signs
       every token), the database password, and every key in the
       inventory below.

  Lost poindexter_secret_key (encrypted blobs unreadable)
    -> See disaster-recovery.md CONFIG-2, then come back here and
       follow "Re-seeding from scratch" for every secret you actually use.
```

---

## How rotation works (quick model)

Every encrypted secret follows this lifecycle:

1. **Generate** a new value (via the provider's UI / API, or `openssl rand`)
2. **Set** the new value into `app_settings` via `poindexter settings set <key> "<value>" --secret` or the `set_secret(...)` Python helper. Either path encrypts under the current `POINDEXTER_SECRET_KEY`.
3. **Restart** what uses it. Most code reads a secret each time it needs one, so a restart is often unnecessary, but it is quick and it settles the question.
4. **Verify** the rotation by triggering a real downstream call (test webhook, test alert, etc.).
5. **Revoke** the old value at the provider (when applicable).

The `poindexter settings set <key> "<value>" --secret` CLI (or direct DB UPDATE, or the `set_secret` Python helper) is your write surface. The `poindexter settings get <key>` command shows `******* (encrypted)` for `is_secret=true` rows; pass `poindexter settings get <key> --reveal` to decrypt and print the plaintext (value to stdout, exposure warning to stderr) when you need to read one back.

---

## Two kinds of secret, two ways to apply a change

|            | In `app_settings`                                  | In `bootstrap.toml`                                            |
| ---------- | -------------------------------------------------- | -------------------------------------------------------------- |
| Which      | Everything in the inventory below                  | `database_url`, `poindexter_secret_key`, container passwords   |
| Set with   | `poindexter settings set <key> "<value>" --secret` | A text editor. Keys are lowercase                              |
| Applied by | `docker restart <container>`                       | `bash scripts/start-stack.sh up -d` from the deployed checkout |

`docker restart` never picks up a changed `bootstrap.toml`. A container keeps the
environment it was created with, and only `start-stack.sh up -d` creates it again.

---

## Inventory

What a full install holds. See yours, names only:

```bash
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT key, value <> '' AS has_value, updated_at::date FROM app_settings WHERE is_secret ORDER BY key"
```

| Key                                                                   | Used for                                                     | Rotate via                                                  |
| --------------------------------------------------------------------- | ------------------------------------------------------------ | ----------------------------------------------------------- |
| `database_url` (bootstrap)                                            | The database login                                           | [§ database_url](#database_url)                             |
| `poindexter_secret_key` (bootstrap)                                   | Encrypts the other secrets and signs the API's tokens        | [§ poindexter_secret_key](#poindexter_secret_key)           |
| `<consumer>_oauth_client_secret`                                      | Each client's sign-in to the API                             | [§ OAuth client secrets](#oauth-client-secrets)             |
| `grafana_webhook_oauth_jwt`                                           | Grafana alerts → worker                                      | [§ OAuth client secrets](#oauth-client-secrets)             |
| `grafana_api_token`                                                   | Worker and brain → Grafana's API                             | [§ grafana_api_token](#grafana_api_token)                   |
| `alertmanager_webhook_token`                                          | Alertmanager → worker                                        | [§ alertmanager_webhook_token](#alertmanager_webhook_token) |
| `mcp_http_probe_recovery_token`                                       | Brain → the host's Recovery Agent                            | [§ Shared with something else](#shared-with-something-else) |
| `revalidate_secret`                                                   | Worker → the public site's cache refresh                     | [§ revalidate_secret](#revalidate_secret)                   |
| `newsletter_unsubscribe_relay_secret`, `sentry_relay_secret`          | Worker → the Cloudflare relays                               | [§ Shared with something else](#shared-with-something-else) |
| `telegram_bot_token`                                                  | Critical alerts                                              | [§ telegram_bot_token](#telegram_bot_token)                 |
| `discord_ops_webhook_url`, `discord_bot_token`                        | Discord notices, the bot                                     | [§ Discord](#discord)                                       |
| `anthropic_api_key`                                                   | The writer, wherever a step is pinned to a Claude model      | [§ Provider API keys](#provider-api-keys)                   |
| `openai_api_key`, `gemini_api_key`                                    | Only if a `*_model` setting names one of their models        | [§ Provider API keys](#provider-api-keys)                   |
| `pexels_api_key`, `huggingface_token`, `devto_api_key`                | Stock images, model downloads, dev.to                        | [§ Provider API keys](#provider-api-keys)                   |
| `resend_api_key`, `cloudflare_analytics_api_token`, `gh_token`        | Newsletter, page views, GitHub checks                        | [§ Provider API keys](#provider-api-keys)                   |
| `lemon_squeezy_api_key`, `pro_delivery_github_token`                  | Subscriptions and access to the paid repository              | [§ Provider API keys](#provider-api-keys)                   |
| `lemon_squeezy_webhook_secret`, `resend_webhook_secret`               | Signature checks on incoming webhooks                        | [§ Webhook signing secrets](#webhook-signing-secrets)       |
| `storage_secret_key` (with `storage_access_key`)                      | The public site's bucket                                     | [§ Storage keys](#storage-keys)                             |
| `offsite_backup_restic_password`, `offsite_backup_s3_*`               | The off-site backup                                          | [§ Off-site backup](#off-site-backup)                       |
| `plugin.publish_adapter.youtube.*`                                    | YouTube uploads                                              | [§ Google and YouTube](#google-and-youtube)                 |
| `google_oauth_client_secret`, `google_oauth_refresh_token`            | Search Console and Analytics                                 | [§ Google and YouTube](#google-and-youtube)                 |
| `postiz_api_key`, `uptime_kuma_api_key`, `glitchtip_triage_api_token` | Local services' own API keys                                 | [§ Local services](#local-services)                         |
| `langfuse_public_key`, `langfuse_secret_key`, `livekit_api_*`         | Traces, voice. Mirrors of values in `bootstrap.toml`         | [§ Local services](#local-services)                         |
| `indexnow_key`                                                        | Search engine pings. Public by design, so not worth rotating | n/a                                                         |

**Stored but read by nothing.** `jwt_secret_key`, `jwt_secret`, `secret_key`,
`grafana_api_key`, `google_api_key`, `notion_api_key` and `elevenlabs_api_key`
have rows on older installs and no code that reads them. Do not rotate them:
revoke the key at the provider if it is still live there, and leave the row.
API tokens are signed with `poindexter_secret_key`, not with either JWT row.

---

## Generic procedure

```bash
# 1. Make the new value at the provider, or: openssl rand -base64 32
# 2. Store it without putting it in your shell history
read -rs VALUE && poindexter settings set <key> "$VALUE" --secret; unset VALUE
# 3. Restart what uses it
docker restart poindexter-worker poindexter-prefect-worker poindexter-brain-daemon
# 4. Make something use it, and look at the result
# 5. Only then revoke the old value at the provider
```

`read -rs` waits for you to paste the value and press Enter, and shows nothing.
The value is on the command line of the `poindexter` process for the second it
runs. On a machine other people log in to, use the `set_secret` helper in
`plugins/secrets.py` instead.

---

## Per-key rotation procedures

### `database_url`

**When to rotate.** The password leaked, or you are moving the database.

The password is in two places in `bootstrap.toml`: inside `database_url`, and as
`local_postgres_password`, which is what compose gives the containers. Change
both. Use letters and digits only, so the URL needs no escaping.

```bash
# 1. Change it on the server. \password asks twice and sends only a hash.
docker exec -it poindexter-postgres-local psql -U poindexter -d postgres -c '\password poindexter'

# 2. Edit ~/.poindexter/bootstrap.toml: database_url AND local_postgres_password

# 3. Recreate the containers, from the deployed checkout
bash scripts/start-stack.sh up -d

# 4. Host services read the address once, when they start
sudo systemctl restart poindexter-gpu-scraper poindexter-mcp-http poindexter-recovery-agent
```

Between steps 1 and 3 the stack cannot open new connections, so have the edit
ready first.

**Verify.** Sign in through the published port. A check inside the container
proves nothing, because Postgres trusts local connections there.

```bash
poindexter setup --check            # "postgres connection" is OK
curl -s http://localhost:8002/api/health | python3 -m json.tool
docker logs --since 5m poindexter-postgres-local 2>&1 | grep -c "password authentication failed"   # 0
```

---

### `poindexter_secret_key`

**What it does.** Encrypts every secret in `app_settings`, and signs the API's
tokens. Containers see it as `POINDEXTER_SECRET_KEY`; in `bootstrap.toml` the
name is lowercase.

**When to rotate.** After a suspected leak. Losing it is a different problem:
[`disaster-recovery.md`](./disaster-recovery) CONFIG-2.

`rotate_key` decrypts every secret with the old key and stores it again with the
new one. It is all or nothing: if one row cannot be read, nothing changes.

```bash
# 1. Make the new key and save it in your password manager now
export NEW_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"; echo "$NEW_KEY"

# 2. Re-encrypt. The old key is already in the worker's environment.
docker exec -i -e NEW_KEY poindexter-worker python - <<'PY'
import asyncio, asyncpg, os
from poindexter.plugins.secrets import rotate_key

async def main():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    print("rotated", await rotate_key(conn, os.environ["POINDEXTER_SECRET_KEY"], os.environ["NEW_KEY"]))
    await conn.close()

asyncio.run(main())
PY

# 3. Put it in ~/.poindexter/bootstrap.toml as poindexter_secret_key = "<new key>"

# 4. Recreate everything that holds the old one, from the deployed checkout
bash scripts/start-stack.sh up -d
sudo systemctl restart poindexter-mcp-http poindexter-recovery-agent
unset NEW_KEY

# 5. Tokens signed with the old key stop working. Clients fetch new ones by
#    themselves; Grafana's is long-lived and has to be made again.
poindexter auth mint-grafana-token --help
```

Do steps 2 to 4 without a break. In between, the running containers cannot read
any secret.

**Verify.**

```bash
docker logs --since 5m poindexter-worker 2>&1 | grep -c SecretsError    # 0
poindexter settings get telegram_bot_token --reveal > /dev/null && echo readable
```

**Keep the old key.** A database backup from before the rotation holds secrets
encrypted with it, and restoring one needs it. Keep it in the password manager,
labelled with the date, until the last such backup is gone. The off-site copy
keeps some for months.

---

### OAuth client secrets

**Lives in.** `app_settings.<consumer>_oauth_client_id` /
`app_settings.<consumer>_oauth_client_secret` (encrypted, `is_secret=true`).
One pair per consumer (`cli`, `mcp`, `mcp_gladlabs`, `brain`, `scripts`,
`openclaw`).

**Used for.** OAuth 2.1 Client Credentials Grant — every consumer mints
short-lived JWTs by hitting `POST /token` with its client_id +
client_secret. The legacy static-Bearer plumbing
(`POINDEXTER_KEY` / `GLADLABS_KEY` / `app_settings.api_token` /
`app_settings.api_auth_token`) was removed in
Glad-Labs/poindexter#249 (2026-05-05).

**Procedure.** The migrate commands rotate the client_secret atomically and
push the new value into the consumer's config file (`~/.claude.json`,
`~/.openclaw/openclaw.json`, `~/.poindexter/bootstrap.toml`, etc.).

```bash
# Rotate one consumer
poindexter auth migrate-cli            # CLI
poindexter auth migrate-mcp            # public MCP server
poindexter auth migrate-mcp-gladlabs   # operator MCP server
poindexter auth migrate-brain          # brain daemon
poindexter auth migrate-scripts        # ad-hoc scripts client
poindexter auth migrate-openclaw       # OpenClaw bridge

# Or rotate the token Grafana sends its alerts to the worker with
poindexter auth mint-grafana-token

# Restart consumers so they re-read their configs
docker restart poindexter-worker poindexter-brain-daemon
# Restart Claude Desktop (and OpenClaw, if you use it) so they re-read their configs.
sudo systemctl restart poindexter-mcp-http
```

**Verify.**

```bash
# The CLI signs every API call with its own OAuth client, so any
# API-backed command proves the rotated client works end to end:
poindexter tasks list --limit 1

# For a raw curl call, mint a JWT from a client's id + secret
# (`register-client` and the `migrate-*` commands print them once):
JWT=$(poindexter auth mint-token --client-id "<client_id>" --client-secret "<client_secret>")
curl -sH "Authorization: Bearer $JWT" http://localhost:8002/api/health \
  -o /dev/null -w "%{http_code}\n"
# Expected: 200

# An old (pre-rotation) JWT or an unprovisioned client should 401
```

**Reference.** Consumer wiring lives in `services/auth/oauth_client.py`
and `poindexter/cli/auth.py`. The umbrella OAuth migration is umbrella issue
Glad-Labs/poindexter#241.

---

### `revalidate_secret`

**Lives in.** `app_settings.revalidate_secret` (encrypted).

**Used for.** Worker → Vercel ISR revalidation. Sent as `x-revalidate-secret` header. The Vercel function compares against an env var on the Vercel side.

**Procedure.**

```bash
# 1. Generate
NEW=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")

# 2. Set in DB
poindexter settings set revalidate_secret "$NEW" --secret

# 3. In the Vercel dashboard: the project -> Settings -> Environment Variables
#    -> REVALIDATE_SECRET (Production) -> paste the same value

# 4. Redeploy: Deployments -> the current one -> Redeploy. A variable only
#    reaches a new deployment, and refreshes get a 401 until it is live.

# 5. Restart worker so it picks up the new value
docker restart poindexter-worker poindexter-prefect-worker
```

**Verify.**

```bash
# Trigger a revalidation against a real post slug ($JWT minted as shown
# under "OAuth client secrets" above)
curl -s -X POST http://localhost:8002/api/revalidate-cache \
  -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \
  -d '{"paths": ["/posts/<some-slug>"]}'
# Expected: {"success": true, "message": "Cache revalidation successful", ...}
# A wrong secret shows as "success": false with "status_code": 401.
```

---

### `alertmanager_webhook_token`

**Used for.** Alertmanager signs in to the worker with it. The worker reads the
setting; Alertmanager reads a file on the host. Both must hold the same value.

```bash
NEW="$(openssl rand -hex 32)"
poindexter settings set alertmanager_webhook_token "$NEW" --secret
printf %s "$NEW" > ~/.poindexter/alertmanager-webhook-token
unset NEW
docker restart poindexter-worker poindexter-alertmanager
```

**Verify.** `docker logs --since 10m poindexter-alertmanager 2>&1 | grep -c 401` is 0. If it is not, the `AlertmanagerNotificationErrors` rule fires.

---

### `telegram_bot_token`

**Lives in.** `app_settings.telegram_bot_token` (encrypted) AND optionally `bootstrap.toml` (operator notification fallback).

**When to rotate.** Suspected leak (the token is in the URL path of every Telegram API call — it's surprisingly leaky). Or @BotFather forced rotation.

**Procedure.**

```bash
# 1. Open Telegram, message @BotFather:
#    /mybots -> select your bot -> API Token -> Revoke current token
#    BotFather hands you the new token. Save it.

# 2. Set in DB
poindexter settings set telegram_bot_token "<new-token>" --secret

# 3. ALSO update bootstrap.toml fallback (for operator notifications when DB is down)
# Edit ~/.poindexter/bootstrap.toml -> telegram_bot_token = "<new-token>"
chmod 600 ~/.poindexter/bootstrap.toml

# 4. Restart consumers
bash scripts/start-stack.sh up -d       # for containers that get it from bootstrap.toml
docker restart poindexter-worker poindexter-brain-daemon poindexter-alertmanager
```

**Verify.**

```bash
# Ask Telegram whether the new token is valid (no message is sent):
curl -s "https://api.telegram.org/bot<new-token>/getMe"
# Expected: {"ok":true,"result":{... "is_bot":true ...}}
# There is no "send a test alert" endpoint; the next critical page from the
# brain confirms delivery to your chat.
```

---

### Discord

**`discord_ops_webhook_url`** (the address contains the secret). In Discord:
Server Settings → Integrations → Webhooks. An address cannot be changed, so make a
new webhook, store its URL, then delete the old one. If `bootstrap.toml` has the
key too, change it there as well; it is used when the database is down.

**`discord_bot_token`**. https://discord.com/developers/applications → your app →
Bot → Reset Token. That ends the old one at once.

Then the generic procedure.

---

### Provider API keys

Make the new key, follow the generic procedure, check, then delete the old key.

| Key                              | Where                                          | How to check it                                                 |
| -------------------------------- | ---------------------------------------------- | --------------------------------------------------------------- |
| `anthropic_api_key`              | https://console.anthropic.com/settings/keys    | The next post's writer step in Langfuse (http://localhost:3010) |
| `openai_api_key`                 | https://platform.openai.com/api-keys           | Same, for a step pinned to one of its models                    |
| `gemini_api_key`                 | https://aistudio.google.com/apikey             | Same                                                            |
| `pexels_api_key`                 | https://www.pexels.com/api/                    | The brain checks it and reports a refused key                   |
| `huggingface_token`              | https://huggingface.co/settings/tokens         | The next model download                                         |
| `resend_api_key`                 | https://resend.com/api-keys                    | The daily signup check passes                                   |
| `cloudflare_analytics_api_token` | https://dash.cloudflare.com/profile/api-tokens | `sync_cloudflare_analytics` succeeds within 5 minutes           |
| `gh_token`                       | https://github.com/settings/tokens             | The brain's pull-request and branch checks stop failing         |
| `pro_delivery_github_token`      | Same                                           | `sync_pro_subscriptions` succeeds                               |
| `lemon_squeezy_api_key`          | Lemon Squeezy → Settings → API                 | Same                                                            |
| `devto_api_key`                  | https://dev.to/settings/extensions             | See below                                                       |

**What stops a paid key from running up a bill.** `daily_spend_limit_usd` and
`monthly_spend_limit_usd` are hard limits on paid API calls and are always on.
A provider is only called when a `*_model` setting names one of its models.

**How a dead dev.to key shows.** `crosspost_to_devto` fails ("Dev.to refused
devto_api_key (HTTP 401)") the first time it has a post to send, and files a
`job_failure` finding. No post is marked, so everything eligible is sent once the
key is replaced. The key is only tried when a post is eligible, so a quiet week
does not prove it works.

---

### Webhook signing secrets

`lemon_squeezy_webhook_secret` and `resend_webhook_secret`: copy the new signing
secret from the provider's webhook page, then the generic procedure.

The two routes that check them are only useful on a worker the internet can reach.
An install behind a private network reads the same events by polling instead, and
these two can stay empty. If you run the Lemon Squeezy relay, it holds a copy:
see the next section.

---

### Shared with something else

The same value has to be in two places. Change both, one straight after the other.

| Setting                               | The other copy                                                                                           |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `newsletter_unsubscribe_relay_secret` | `npx wrangler secret put UNSUBSCRIBE_RELAY_SECRET` in `infrastructure/cloudflare/unsubscribe-relay`      |
| `sentry_relay_secret`                 | `npx wrangler secret put SENTRY_RELAY_SECRET` in `infrastructure/cloudflare/sentry-relay`                |
| `lemon_squeezy_webhook_secret`        | `npx wrangler secret put LS_WEBHOOK_SECRET` in `infrastructure/cloudflare/ls-webhook-relay`, if deployed |
| `mcp_http_probe_recovery_token`       | `poindexter_recovery_token` in `bootstrap.toml`, then `sudo systemctl restart poindexter-recovery-agent` |

---

### Storage keys

Keys: `storage_access_key` (the access key id, stored plain) + `storage_secret_key` (encrypted). Provider-agnostic — works with R2, S3, B2, MinIO. Old `cloudflare_r2_*` keys are deprecated fallbacks. There is no `storage_token` setting.

**Procedure.**

```bash
# 1. At your storage provider (R2/S3/etc.) -> create new access key, deactivate old
# 2. poindexter settings set storage_access_key "<new-access-key-id>"
#    poindexter settings set storage_secret_key "<new-secret-key>" --secret
# 3. docker restart poindexter-worker
```

Uploads run in `poindexter-prefect-worker` too, so restart both.

**Verify.** `docker exec poindexter-worker python /app/scripts/verify_r2_credentials.py`
writes, reads and deletes a test object. Deactivate the old key only after that passes.

---

### Off-site backup

`offsite_backup_s3_access_key_id` and `offsite_backup_s3_secret_access_key`: make a
new key at the storage provider with the same rights
([`backups.md`](./backups)), store both, then
`bash scripts/start-stack.sh up -d backup-offsite` (it hands the values to the
container) and `poindexter backup run`.

`offsite_backup_restic_password` opens the repository. Setting a new value here
does **not** change it: the repository keeps the old password, and the next
backup fails. Change it in the repository first with `restic key passwd`, which
needs a key that may delete, then store the same value here.

**Update your password manager in the same sitting.** These values are what opens
the backup after the machine is gone. `poindexter backup verify-recovery` proves
the copies you kept.

---

### Google and YouTube

- **YouTube uploads** (`plugin.publish_adapter.youtube.*`):
  `poindexter integrations youtube setup` signs in again and stores all three.
- **Search Console and Analytics** (`google_oauth_*`):
  `python scripts/google-oauth-setup.py` signs in and prints the commands that
  store the result.

---

### `grafana_api_token`

http://localhost:3000 → Administration → Service accounts → the account → Add
token. Then the generic procedure, and delete the old token there.

---

### Local services

- **`postiz_api_key`**: Postiz (http://localhost:5003) → Settings → Public API.
- **`uptime_kuma_api_key`**: Uptime Kuma (http://localhost:3002) → Settings → API
  Keys. The brain writes it to a file for Prometheus, whose `uptime-kuma` target
  at http://localhost:9091/targets then reads as up.
- **`glitchtip_triage_api_token`**: GlitchTip (http://localhost:8080) → Profile →
  Auth Tokens.
- **`langfuse_*` and `livekit_*`**: the same values are in `bootstrap.toml`, where
  the containers get them. Change them there, run
  `bash scripts/start-stack.sh up -d`, then store them in `app_settings` too.
  Langfuse keys that already exist are managed on its own project settings page.
- **`redis_url`**: nothing reads it since the in-app Redis cache was removed on
  2026-12-27. Leave it empty.

---

## Re-seeding from scratch (after losing `poindexter_secret_key`)

Every secret in `app_settings` is empty. In this order:

1. **The clients' own sign-ins:** `poindexter auth migrate-cli`, then
   `migrate-brain`, `migrate-mcp` and `migrate-scripts`.
2. **Alerts,** so you hear about the rest: `telegram_bot_token`,
   `discord_ops_webhook_url`, `alertmanager_webhook_token`,
   `poindexter auth mint-grafana-token`.
3. **Publishing:** `storage_secret_key`, `revalidate_secret`, and
   `anthropic_api_key` if the writer is a Claude model.
4. **The off-site backup.** Same values as before, from your password manager. A
   new restic password would not open the existing repository.
5. **The rest of the inventory,** for the features you use. Each job that misses
   one says so in a finding.

---

## Verification — was the rotation actually applied?

```bash
# Confirm the row is encrypted (starts with enc:v1:)
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT key, value LIKE 'enc:v1:%' AS encrypted, length(value) AS len, updated_at
   FROM app_settings WHERE key = '<KEY>';"

# Confirm the worker can decrypt it (no SecretsError in logs)
docker logs poindexter-worker --since=2m 2>&1 | grep -i "SecretsError\|<KEY>"

# Trigger a downstream call that uses the secret. Look for HTTP 2xx, not 401.
```

---

## How often

There is no built-in reminder and no fixed schedule. A reasonable one:

- **At once:** anything that appeared in a log, a commit, a screenshot or a chat.
- **Yearly:** provider API keys and the storage keys.
- **When the provider says so:** some tokens expire. `check_credential_expiry`
  warns ahead of the ones that carry a date.
- **Otherwise leave alone:** `poindexter_secret_key`, the database password and
  bot tokens. Changing them is riskier than keeping them, unless they leaked.

---

## See also

- [`disaster-recovery.md`](./disaster-recovery) — recovery from lost key (CONFIG-2)
- [`incident-response.md`](./incident-response) — alert routing
- `src/cofounder_agent/poindexter/plugins/secrets.py` — encryption module reference
- `src/cofounder_agent/poindexter/cli/auth.py` — implementation of `poindexter auth migrate-*`
