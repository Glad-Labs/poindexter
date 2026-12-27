"""Handler modules for each integration surface.

Import side-effects register handlers via
``integrations.registry.register_handler`` decorators. Adding a new
handler = add a new module here and add an import line in :func:`load_all`.

We do eager imports rather than entry_point discovery because:

- Handlers are first-party Poindexter code, not third-party plugins.
- Explicit import is faster and easier to reason about than
  ``importlib.metadata.entry_points()`` + ``__import__``.
- Third-party plugin handlers (when they arrive) can register
  themselves via the public ``services.integrations.register_handler``
  decorator from their own ``pyproject.toml`` entry_point target.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def load_all() -> None:
    """Import every handler module so their decorators fire.

    Called once at FastAPI startup (and at scheduler startup in the
    worker process). Idempotent — subsequent calls no-op because the
    registry enforces single-registration.
    """
    # Import inside the function so module import doesn't load handlers
    # during test collection unless load_all() is called. Keep the
    # list alphabetized inside the import block; surface comments below
    # provide a quick reference for which handler owns which surface.

    # webhook.* inbound surface: no first-party handlers. The three inbound
    #   handlers were retired 2026-07-05 — their generic dispatcher was deleted
    #   2026-05-09, so nothing invoked them; the live inbound webhooks are
    #   bespoke routes (routes/alertmanager_webhook_routes.py +
    #   routes/external_webhooks.py), not registry handlers.
    # outbound.* surface: outbound_apprise, outbound_vercel_isr
    #   (outbound_telegram retains Bot API helpers for pipeline_streaming but
    #    no longer registers a handler; outbound_discord was deleted — both
    #    superseded by the generic apprise_notify handler.)
    # publishing.* surface: publishing_postiz_video, publishing_youtube
    #   (publishing_mastodon was deleted 2026-06-29 — the legacy direct
    #    social_adapters distribution path is retired; social distribution
    #    now flows through Postiz via the social.generate_drafts atom.)
    # retention.* surface: retention_checkpoint_prune, retention_downsample,
    #                      retention_embeddings_collapse, retention_embeddings_orphan_prune,
    #                      retention_summarize_to_table, retention_ttl_prune
    # tap.* surface: tap_builtin_topic_source, tap_corsair_csv,
    #                tap_external_metrics_writer, tap_singer_subprocess,
    #                tap_youtube_reporting, tap_youtube_search_terms
    from poindexter.services.integrations.handlers import (  # noqa: F401
        outbound_apprise,
        outbound_vercel_isr,
        publishing_postiz_video,
        publishing_youtube,
        retention_checkpoint_prune,
        retention_downsample,
        retention_embeddings_collapse,
        retention_embeddings_orphan_prune,
        retention_summarize_to_table,
        retention_ttl_prune,
        tap_builtin_topic_source,
        tap_corsair_csv,
        tap_external_metrics_writer,
        tap_singer_subprocess,
        tap_youtube_reporting,
        tap_youtube_search_terms,
    )

    # Reference the imported names so static analyzers don't drop them
    # — the import is purely for the @register_handler side effects.
    _ = (
        outbound_apprise, outbound_vercel_isr,
        publishing_postiz_video, publishing_youtube,
        retention_checkpoint_prune, retention_downsample,
        retention_embeddings_collapse, retention_embeddings_orphan_prune,
        retention_summarize_to_table, retention_ttl_prune,
        tap_builtin_topic_source, tap_corsair_csv,
        tap_external_metrics_writer, tap_singer_subprocess,
        tap_youtube_reporting, tap_youtube_search_terms,
    )

    logger.info("integrations.handlers.load_all: handler modules imported")
