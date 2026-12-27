# OAuth tokens for Grafana alert webhooks

Grafana sends its alerts to the worker (`POST /api/webhooks/alertmanager`), and
the worker only accepts them with a token. The token is a JWT you mint once and
replace before it expires.

## Set it up

```bash
poindexter auth mint-grafana-token --persist --ttl 365d
```

```bash
bash scripts/start-stack.sh up -d --force-recreate --no-deps grafana
```

The first command registers an OAuth client named `grafana-alerts` (first time
only), mints a token for it and stores the token encrypted in
`grafana_webhook_oauth_jwt`. The second restarts Grafana: `start-stack.sh` decrypts
the token, passes it as `$GRAFANA_WEBHOOK_TOKEN`, and
`infrastructure/grafana/provisioning/alerting/contact-points.yml` puts it on the
`Poindexter Webhook` contact point.

A plain `docker restart` is not enough. It keeps the old environment.

## Check it works

In Grafana, open **Alerting → Contact points**, pick `Poindexter Webhook` and press
**Test**. Then look at the worker:

```bash
docker logs --since 5m poindexter-worker 2>&1 | grep -i "alertmanager webhook"
# alertmanager webhook: received=1 persisted=1 paged=0 remediated=0
```

## Replace it

`check_credential_expiry` runs daily and posts `credential_expiring` to Discord
three weeks before the token runs out (`credential_expiry_warn_days`, 21). When it
does, run the two setup commands again. The old token keeps working until its own
expiry date, so nothing is missed in between.

If nobody replaces it, the worker answers every Grafana alert with 401 and those
alerts stop. Prometheus alerts take another route and keep working.

## If the token leaked

Tokens are checked by signature, not looked up, so **revoking the client does not
stop a token that already exists**. It only stops new ones. The leaked token works
until its expiry date unless you replace `poindexter_secret_key`, which signs every
token and also encrypts every stored secret. That is a big job
([secret-rotation.md](secret-rotation.md)), so weigh it against what the token can
do: read and write through the worker's API.

To stop new tokens for that client:

```bash
poindexter auth list-clients | grep grafana-alerts
poindexter auth revoke-client --client-id pdx_<the id>
poindexter settings set grafana_oauth_client_id "" --secret
poindexter settings set grafana_oauth_client_secret "" --secret
```

and run the two setup commands again.

## Troubleshooting

| What you see                          | Likely cause                                                                                           |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `401 Unauthorized` on test            | The token expired, or Grafana still runs with an older one. Run both setup commands.                   |
| `503 Service Unavailable`             | No valid token was sent and `alertmanager_webhook_token` is empty, so there was nothing to compare to. |
| Test succeeds, real alerts never fire | The alert rule does not route to `Poindexter Webhook`.                                                 |

## Good to know

- **Without `--persist`** the command only prints the token, for pasting into a
  contact point by hand (**Custom HTTP headers** → `Authorization` →
  `Bearer <token>`). It is not stored, so nothing warns before it expires.
- **This route also accepts a fixed token**, `alertmanager_webhook_token`. It is the
  one worker route that still does (`verify_alertmanager_token` in
  `routes/alertmanager_webhook_routes.py`).
- **Why `settings:` and not `secure_settings:`** in the contact-point file: Grafana
  13.0.1 does not fill environment variables into `secure_settings:` when it reads
  provisioning files. It encrypts the value itself either way.
- **Why not Grafana's own OAuth option:** its webhook contact point can't renew a
  client-credentials token on a headless install.
