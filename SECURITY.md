# Security Policy

**Last Updated:** 2026-12-23

Poindexter is built by [Glad Labs LLC](https://www.gladlabs.io) and licensed under Apache 2.0. This document covers how to report vulnerabilities, how to handle secrets, and the security architecture of a default Poindexter install.

---

## Reporting Vulnerabilities

**Preferred — GitHub Security Advisories:** <https://github.com/Glad-Labs/poindexter/security/advisories/new>

GitHub's private vulnerability reporting keeps the conversation private, triages more reliably than email, and lets the maintainer + reporter collaborate on a fix before public disclosure. This is the fastest route to a response.

**Fallback — email:** `security@gladlabs.io` with subject `[SECURITY] Vulnerability Report`. Use this only if GitHub Advisories aren't workable for you; the maintainer's email inbox is noisy so the response time on that channel is slower.

Do **not** create public GitHub issues for security vulnerabilities.

Expected response timeline:

- **Initial response:** within 48–72 hours of report (faster via Advisories than email).
- **Fix deadline before public disclosure:** 30 days.

If a vulnerability requires longer than 30 days to fix responsibly we will tell you and agree on a longer disclosure window.

---

## Authentication

All protected Poindexter API endpoints require an **OAuth 2.1 Client
Credentials** grant. Every consumer (CLI, MCP, brain daemon, ad-hoc
scripts, OpenClaw, the operator-only MCP server) mints short-lived
scoped JWTs through the worker's `POST /token` endpoint against a
registered row in the `oauth_clients` table:

```
Authorization: Bearer <JWT>
```

The legacy static-Bearer fallback — the `API_TOKEN` environment
variable, the in-DB `app_settings.api_token` /
`app_settings.api_auth_token` rows, and the `POINDEXTER_KEY` /
`GLADLABS_KEY` shortcuts — was removed when Phase 3 of the OAuth
cutover landed (Glad-Labs/poindexter#249, 2026-05-05). There is no
static API token plumbing left in the codebase; do not look for one.

### Provisioning a consumer

`poindexter setup` provisions the initial **CLI** client on fresh
installs and stores its `client_id` + `client_secret` encrypted in
`app_settings` (`cli_oauth_client_id` / `cli_oauth_client_secret`). Other
consumers register their own clients via the per-consumer migrate commands:

```bash
poindexter auth migrate-cli            # CLI (re-provision / rotate)
poindexter auth migrate-mcp            # public MCP server
poindexter auth migrate-mcp-gladlabs   # operator-only MCP server
poindexter auth migrate-brain          # brain daemon
poindexter auth migrate-scripts        # ad-hoc scripts client
poindexter auth migrate-openclaw       # OpenClaw bridge
```

Each command inserts (or rotates) the consumer's row in `oauth_clients`
and stores the credentials encrypted in `app_settings`
(`<consumer>_oauth_client_id` / `_client_secret`). Where a consumer cannot
read the database, the command also writes or prints what its config file
needs: `migrate-scripts` writes `~/.poindexter/bootstrap.toml`, and
`migrate-openclaw` prints an env block to paste into
`~/.openclaw/openclaw.json`.

### Minting a JWT

For day-to-day curl tests, mint a JWT via the CLI:

```bash
JWT=$(poindexter auth mint-token --client-id "<client_id>" --client-secret "<client_secret>")
curl -H "Authorization: Bearer $JWT" http://localhost:8002/api/health
```

The CLI itself needs none of this: every `poindexter` command that talks to
the API mints its own token from the stored CLI client.

Or hit the token endpoint directly (handy from scripts that already
have their `client_id` + `client_secret`):

```bash
curl -X POST http://localhost:8002/token \
  -d grant_type=client_credentials \
  -d client_id=<pdx_xxx> \
  -d client_secret=<secret>
# → {"access_token": "<JWT>", "token_type": "Bearer", "expires_in": 3600, ...}
```

Tokens are short-lived (default 1 hour) and per-consumer-scoped — a
brain-scoped JWT cannot mint posts; a CLI-scoped JWT cannot reach
operator-only routes. Consumer wiring lives in
`src/cofounder_agent/poindexter/services/auth/oauth_client.py` and
`src/cofounder_agent/poindexter/cli/auth.py`.

### Production-mode enforcement

`development_mode=true` in `app_settings` enables a `dev-token` bypass. The
worker does not refuse to start with it set; instead the bypass is checked
on every request and **refused unless the install is positively a
development environment** (the `environment` setting or the `ENVIRONMENT`
variable says so). Do not flip `development_mode=true` in any environment
that's reachable from outside your machine.

---

## Secrets Management

### Never commit to git

The following are gitignored and must never appear in commits, public dashboards, or screenshots:

- `oauth_clients.client_secret` rows — per-consumer OAuth credentials (encrypted at rest, but treat the plaintext you copy into config files as a high-value secret)
- `POINDEXTER_SECRET_KEY` — the encryption key that wraps every other `is_secret=true` row, and also the signing key for the OAuth token endpoint's JWTs
- `LOCAL_POSTGRES_PASSWORD` — local Postgres password
- `GRAFANA_PASSWORD`, `PGADMIN_PASSWORD` — admin UI passwords
- `revalidate_secret` — Vercel ISR revalidation header
- `PEXELS_API_KEY` — optional stock-image search key
- Cloud model API keys (Anthropic, OpenAI-compatible, etc.) if you point a
  `*_model` setting at a cloud model. The default install is Ollama-only —
  paid keys never need to be set for a stock install.
- Any cloud `DATABASE_URL` if you connect Poindexter to an external Postgres
- `SENTRY_DSN` — error tracking endpoint (not strictly secret, but treat it as private)

### Where secrets live in a default install

- **Bootstrap secrets (infrastructure):** `~/.poindexter/bootstrap.toml` — database URL, the encryption key (`POINDEXTER_SECRET_KEY`), Docker stack passwords, and the shared scripts OAuth client if you ran `migrate-scripts`. Written once by `poindexter setup` with safe file permissions. Never committed to git.
- **Runtime secrets (API keys, webhooks, OAuth client_secrets for non-CLI consumers):** `app_settings` database table with `is_secret=true`, encrypted at rest via `pgcrypto` under `POINDEXTER_SECRET_KEY`. Read via `site_config.get_secret()` which bypasses the in-memory cache and queries the DB directly on each call.
- **No `.env` file is used.** The bootstrap.toml + app_settings pattern replaces all env-var-based secret management.

The canonical inventory + per-key rotation procedures live in
[`docs/operations/secret-rotation.md`](docs/operations/secret-rotation.md).

### Rotation

- **OAuth client secrets:** rotate every 90 days, or immediately on suspected compromise. Re-run the matching `poindexter auth migrate-<consumer>` command — it rotates the row atomically and rewrites the consumer's config file. Restart the consumer so it re-reads the file.
- **`POINDEXTER_SECRET_KEY`:** rotate annually via the `plugins.secrets.rotate_key` helper (see `docs/operations/secret-rotation.md`). This is the doomsday key — losing it without rotation orphans every encrypted row.
- **`LOCAL_POSTGRES_PASSWORD`:** rotate by running `ALTER USER poindexter PASSWORD '<new>'` then updating `~/.poindexter/bootstrap.toml` and restarting the stack.
- **LLM provider keys:** rotate at the provider, then `poindexter settings set <key> "<value>" --secret` (or the `set_secret` Python helper for true secrets). No restart needed — `get_secret()` reads from DB on every call.

### If a secret is exposed

1. Immediately rotate the compromised credential at the source (provider dashboard, or `ALTER USER` for Postgres, or `poindexter auth migrate-<consumer>` for an OAuth pair).
2. For bootstrap secrets: update `~/.poindexter/bootstrap.toml`, then `bash scripts/start-stack.sh down && bash scripts/start-stack.sh`.
3. For runtime secrets in `app_settings`: `poindexter settings set <key> "<new>" --secret`. No restart needed.
4. Verify with any API-backed command, e.g. `poindexter tasks list --limit 1` (it mints a token from the stored CLI client and calls the worker).
5. Audit recent activity in the database (`audit_log` table) for any actions taken with the leaked credential before rotation. Token mints are not recorded in a table of their own; if an OAuth `client_secret` leaked, revoke the client (`poindexter auth revoke-client --client-id <id>`), which the token endpoint honours immediately, and register a new one.

---

## Security Architecture

The default Poindexter install ships with these protections:

- **Input validation:** every request body is validated by FastAPI Pydantic schemas before any business logic runs.
- **SQL injection prevention:** every query uses parameterized placeholders (`$1, $2, …`). f-string SQL is forbidden by code review and a project-wide grep at lint time.
- **Rate limiting:** per-route, per-IP limits on the endpoints that are costly or sensitive (the token endpoint, 10/minute by default; triage; topic seeding from a URL; podcast generation), each tunable as an `app_settings.rate_limit_*_per_ip` row. There is no global per-IP limit across all routes; put one in your reverse proxy if the API is reachable from outside.
- **CORS:** explicit origin whitelist via `allowed_origins` in `app_settings`. No wildcards.
- **Error responses:** internal stack traces and error details are stripped from HTTP responses and logged server-side only. The client gets a generic `{"error": "internal error"}` plus a request ID for support correlation.
- **HTTPS:** enforced by your reverse proxy of choice (Caddy, nginx, Cloudflare Tunnel, Tailscale, your hosting provider). Poindexter does not terminate TLS itself.
- **Container isolation:** every service runs in its own Docker container on the compose network; none uses host networking. Two containers hold more than ordinary privileges, on purpose: the **brain daemon** runs as root with the host's Docker socket mounted (it restarts unhealthy containers) and `SYS_PTRACE` (hang diagnosis), and **cAdvisor** runs `privileged` to read per-container metrics. Treat access to either as access to the host. Root filesystems are not mounted read-only.
- **Default-deny posture:** every settings access fails loud if the value is missing rather than silently using a hardcoded fallback. This means a misconfigured deploy crashes early, before it can run with surprising defaults.

---

## Dependency Audits

Run regularly to catch known CVEs in upstream packages:

```bash
# JavaScript dependencies (frontend)
npm audit

# Python dependencies (backend)
poetry show --outdated
poetry export | pip-audit
```

Automated dependency updates (Dependabot) run only in the maintainer's private source repository, from which this repo is mirrored, so bumps arrive here through the mirror rather than as pull requests. The security gates in `.github/workflows/security.yml` (gitleaks, Trivy, SBOM + grype) run in both. Self-hosted installs are responsible for their own update cadence.

---

## Threat Model — what Poindexter is and isn't designed to handle

Poindexter is designed to run on a single host (physical or VM) controlled by a single operator, optionally with a cloud-hosted public site that pulls static JSON from an S3-compatible bucket. The default install assumes:

- The operator has physical or admin access to the machine running the worker.
- The operator's own network is trusted.
- External access to the worker API is gated by the operator's reverse proxy and per-consumer OAuth 2.1 JWTs.

Out of scope for the default install:

- Multi-tenant SaaS isolation (one Poindexter install = one operator).
- Hardening against a malicious operator with shell access on the same machine.
- Automatic key rotation (you do it manually on schedule).
- WAF / DDoS mitigation (delegate to your reverse proxy or CDN).

If you deploy Poindexter in a way that doesn't match these assumptions, the security model needs review.

---

## Contact

- Vulnerability reports: **security@gladlabs.io**
- General code-of-conduct concerns: **conduct@gladlabs.io**
- Commercial licensing or support inquiries: **sales@gladlabs.io**

---

Apache License 2.0 — see [LICENSE](LICENSE).
