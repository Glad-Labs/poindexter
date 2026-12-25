# Handler: `outbound.vercel_isr`

Triggers Next.js ISR cache revalidation on a Vercel-hosted frontend. Equivalent to calling `trigger_nextjs_revalidation()` from `services.revalidation_service`, but driven by a declarative row.

**Publishing does not use this handler.** It calls `services/revalidation_service.py` directly, configured by the `public_site_url` and `revalidate_secret` settings, so a standard install needs no row here. No row is seeded. Add one to revalidate a second site, or from your own code.

## Payload

```python
{}                                                    # use row defaults
{"paths": ["/posts/foo"]}                              # selective revalidation
{"tags": ["post:foo"]}                                 # tag-based (post:<slug>) revalidation
{"paths": ["/"], "tags": ["posts"]}                    # both
```

Empty/missing keys fall back to `row.config.default_paths` / `row.config.default_tags`, then to built-in defaults (`["/", "/archive"]` and `["posts", "post-index"]`).

## Row configuration

```
name:               vercel_isr  (or any slug)
direction:          outbound
handler_name:       vercel_isr
url:                https://<your-domain>          (handler appends /api/revalidate)
signing_algorithm:  none                            (Vercel uses a header-based secret, not an HMAC signature)
secret_key_ref:     revalidate_secret               (app_settings key for the shared secret)
config:             {
                      "default_paths": ["/", "/archive"],
                      "default_tags": ["posts", "post-index"],
                      "timeout_seconds": 10
                    }
```

## Caller usage

```python
from poindexter.services.integrations.outbound_dispatcher import deliver

await deliver("vercel_isr",
              {"paths": [f"/posts/{slug}"], "tags": [f"post:{slug}"]},
              db_service=db, site_config=site_config)
```

## Operator runbook

### First-time setup

1. Generate a shared secret (any random string). Store it on both sides:
   - Poindexter: `poindexter settings set revalidate_secret '<paste>' --secret`
   - Next.js `.env`: `REVALIDATE_SECRET=<same value>`
2. Ensure the Next.js app has a route at `/api/revalidate` that reads `x-revalidate-secret` and calls `revalidatePath()` / `revalidateTag()` accordingly.
3. Insert the row:
   ```sql
   INSERT INTO webhook_endpoints
     (name, direction, handler_name, url, signing_algorithm, secret_key_ref, enabled, config)
   VALUES ('vercel_isr', 'outbound', 'vercel_isr', 'https://your-site.example.com',
           'none', 'revalidate_secret', TRUE, '{}'::jsonb);
   ```
4. Test:
   ```python
   await deliver("vercel_isr", {"paths": ["/"]}, db_service=db, site_config=sc)
   ```

### Changing the site URL

```sql
UPDATE webhook_endpoints SET url = 'https://newdomain.example' WHERE name = 'vercel_isr';
```

### Rotating the secret

1. Update both sides: `poindexter settings set revalidate_secret '<new>' --secret` AND Next.js env.
2. Redeploy Next.js so it picks up the new env.

### Disabling

```bash
poindexter webhooks disable vercel_isr
```

The caller should catch `OutboundWebhookError` and log it. The page stays stale only until its next revalidation window.

## Response contract

- 200 → success, returns `{"status_code": 200, "paths": [...], "tags": [...]}`
- Non-200 → `RuntimeError` with body (truncated)

## Related

- Framework overview: [Integrations](/docs/integrations/index)
- Sibling handler: `outbound.apprise_notify`
- What publishing uses: `services/revalidation_service.py`
- GH-114 (cache_invalidation_backends — the eventual more-general table for SvelteKit/Nuxt/Cloudflare-purge destinations)
