"""Tests for ``services.media_feed_rebuild``.

Shared, non-fatal helper that rebuilds a media RSS feed on R2 from the
worker's feed route. ``media_approval_service.decide`` calls it after every
decision, so an approve (the item joins the feed) or a reject of an approved
item (it leaves) reaches Apple/Spotify/the video feed immediately, rather than
waiting for the next event-coupled trigger or reconciliation cycle.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services import media_feed_rebuild


def _site_config() -> MagicMock:
    sc = MagicMock()
    sc.get.side_effect = lambda k, d=None: {
        "internal_api_base_url": "http://worker.test:8002",
    }.get(k, d)
    return sc


# ---------------------------------------------------------------------------
# rebuild_feed_for_medium — routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rebuild_feed_for_medium_routes_podcast() -> None:
    sc = _site_config()
    with patch.object(
        media_feed_rebuild, "rebuild_podcast_feed", new=AsyncMock()
    ) as pod, patch.object(
        media_feed_rebuild, "rebuild_video_feed", new=AsyncMock()
    ) as vid:
        await media_feed_rebuild.rebuild_feed_for_medium(sc, "podcast")
    pod.assert_awaited_once_with(sc)
    vid.assert_not_awaited()


@pytest.mark.asyncio
async def test_rebuild_feed_for_medium_routes_video() -> None:
    sc = _site_config()
    with patch.object(
        media_feed_rebuild, "rebuild_podcast_feed", new=AsyncMock()
    ) as pod, patch.object(
        media_feed_rebuild, "rebuild_video_feed", new=AsyncMock()
    ) as vid:
        await media_feed_rebuild.rebuild_feed_for_medium(sc, "video")
    vid.assert_awaited_once_with(sc)
    pod.assert_not_awaited()


@pytest.mark.asyncio
async def test_rebuild_feed_for_medium_video_short_is_noop() -> None:
    """Shorts are dispatched to YouTube Shorts, not an RSS feed — nothing to
    rebuild. Neither feed helper fires."""
    sc = _site_config()
    with patch.object(
        media_feed_rebuild, "rebuild_podcast_feed", new=AsyncMock()
    ) as pod, patch.object(
        media_feed_rebuild, "rebuild_video_feed", new=AsyncMock()
    ) as vid:
        await media_feed_rebuild.rebuild_feed_for_medium(sc, "video_short")
    pod.assert_not_awaited()
    vid.assert_not_awaited()


# ---------------------------------------------------------------------------
# rebuild_{podcast,video}_feed — fetch worker route, upload to R2
# ---------------------------------------------------------------------------


def _mock_httpx_client(feed_text: str, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.text = feed_text
    resp.status_code = status_code
    client = MagicMock()
    client.get = AsyncMock(return_value=resp)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


@pytest.mark.asyncio
async def test_rebuild_podcast_feed_fetches_route_and_uploads_r2_key() -> None:
    sc = _site_config()
    client = _mock_httpx_client("<rss>podcast</rss>")
    upload = AsyncMock(return_value="https://r2.test/podcast/feed.xml")
    r2 = MagicMock()
    r2.upload_to_r2 = upload
    r2.get_object_text = AsyncMock(return_value=None)  # nothing published yet
    with patch("httpx.AsyncClient", return_value=client), patch(
        "poindexter.services.r2_upload_service.R2UploadService", return_value=r2
    ):
        await media_feed_rebuild.rebuild_podcast_feed(sc)
    # GET the worker's podcast feed route ...
    assert "/api/podcast/feed.xml" in client.get.await_args.args[0]
    # ... and upload it to the canonical R2 key.
    assert upload.await_args.args[1] == "podcast/feed.xml"


@pytest.mark.asyncio
async def test_rebuild_video_feed_fetches_route_and_uploads_r2_key() -> None:
    sc = _site_config()
    client = _mock_httpx_client("<rss>video</rss>")
    upload = AsyncMock(return_value="https://r2.test/video/feed.xml")
    r2 = MagicMock()
    r2.upload_to_r2 = upload
    r2.get_object_text = AsyncMock(return_value=None)  # nothing published yet
    with patch("httpx.AsyncClient", return_value=client), patch(
        "poindexter.services.r2_upload_service.R2UploadService", return_value=r2
    ):
        await media_feed_rebuild.rebuild_video_feed(sc)
    assert "/api/video/feed.xml" in client.get.await_args.args[0]
    assert upload.await_args.args[1] == "video/feed.xml"


@pytest.mark.asyncio
async def test_rebuild_is_non_fatal_on_error() -> None:
    """A failure fetching/uploading the feed must never raise — the rebuild is
    additive self-healing, not part of the approval transaction."""
    sc = _site_config()
    with patch("httpx.AsyncClient", side_effect=RuntimeError("worker down")):
        # Must not raise.
        await media_feed_rebuild.rebuild_podcast_feed(sc)


@pytest.mark.asyncio
async def test_unreachable_worker_warning_names_the_cause(caplog) -> None:
    """``str()`` of an httpx timeout is empty, so the old ``%s`` warning read
    ``could not render /api/podcast/feed.xml: `` with no cause at all (in prod
    on 2026-09-10 and 09-27). The warning now names the exception type."""
    import logging

    import httpx

    sc = _site_config()
    client = _mock_httpx_client("")
    client.get = AsyncMock(side_effect=httpx.ReadTimeout(""))
    with patch("httpx.AsyncClient", return_value=client), caplog.at_level(
        logging.WARNING, logger="poindexter.services.media_feed_rebuild",
    ):
        await media_feed_rebuild.rebuild_podcast_feed(sc)
    assert any(
        "could not render /api/podcast/feed.xml: ReadTimeout" in r.message
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_rebuild_never_uploads_a_non_2xx_body() -> None:
    """THE bug this change fixes for the event-driven rebuild path.

    A 503 (storage_public_url unset) or 500 (site_url missing) body is not a
    feed. Uploading it as podcast/feed.xml would publish an error page to
    Apple/Spotify. The rebuild must skip the upload entirely, the same as an
    unreachable worker.
    """
    sc = _site_config()
    client = _mock_httpx_client(
        '{"detail": "storage_public_url not configured"}', status_code=503,
    )
    upload = AsyncMock(return_value="https://r2.test/podcast/feed.xml")
    r2 = MagicMock()
    r2.upload_to_r2 = upload
    with patch("httpx.AsyncClient", return_value=client), patch(
        "poindexter.services.r2_upload_service.R2UploadService", return_value=r2
    ):
        await media_feed_rebuild.rebuild_podcast_feed(sc)
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_rebuild_is_non_fatal_when_the_upload_fails(
    tmp_path, monkeypatch, caplog,
) -> None:
    """The upload half of the same contract. An R2 failure is logged and
    swallowed, and the temp file the feed body was written to is still
    removed. ``media_distribute`` and ``podcast_distribute`` await the rebuild
    without a guard of their own, so a raise here would fail their job."""
    import logging
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    sc = _site_config()
    client = _mock_httpx_client("<rss>podcast</rss>")
    r2 = MagicMock()
    r2.upload_to_r2 = AsyncMock(side_effect=OSError("bucket unreachable"))
    r2.get_object_text = AsyncMock(return_value=None)  # nothing published yet
    with patch("httpx.AsyncClient", return_value=client), patch(
        "poindexter.services.r2_upload_service.R2UploadService", return_value=r2
    ), caplog.at_level(logging.WARNING, logger="poindexter.services.media_feed_rebuild"):
        # Must not raise.
        await media_feed_rebuild.rebuild_podcast_feed(sc)

    r2.upload_to_r2.assert_awaited_once()
    assert any(
        "podcast feed upload failed (non-fatal)" in r.message for r in caplog.records
    )
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# rebuild_{podcast,video}_feed — shrink guard shared with reconcile_feed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rebuild_refuses_a_would_shrink_render() -> None:
    """THE new guard (2026-09-27): an event-driven rebuild firing during a DB
    blip must not ship an empty feed to Apple/Spotify just because it fired at
    publish/approve/dispatch time instead of the 15-minute reconcile loop —
    same asymmetric guard as ``reconcile_feed``, now applied here too."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(0), published=_feed(100))
    finding = MagicMock()
    with cp, rp, patch("poindexter.utils.findings.emit_finding", new=finding):
        await media_feed_rebuild.rebuild_podcast_feed(sc)
    upload.assert_not_awaited()
    finding.assert_called_once()
    assert finding.call_args.kwargs["kind"] == "media_feed_render_collapse"
    assert finding.call_args.kwargs["source"] == "media_feed_rebuild"


@pytest.mark.asyncio
async def test_rebuild_still_publishes_an_ordinary_update() -> None:
    """The guard must not block a normal rebuild — growth still uploads
    exactly like before the guard existed."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(101), published=_feed(100))
    with cp, rp:
        await media_feed_rebuild.rebuild_podcast_feed(sc)
    upload.assert_awaited_once()
    assert upload.await_args.args[1] == "podcast/feed.xml"


@pytest.mark.asyncio
async def test_rebuild_allows_a_shrink_within_tolerance() -> None:
    """An operator un-publishing one post is a legitimate shrink on this path
    too — the guard must not wedge the feed for ordinary edits."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(99), published=_feed(100))
    with cp, rp:
        await media_feed_rebuild.rebuild_video_feed(sc)
    upload.assert_awaited_once()
    assert upload.await_args.args[1] == "video/feed.xml"


# ---------------------------------------------------------------------------
# count_feed_items
# ---------------------------------------------------------------------------


def _feed(n_items: int) -> str:
    """Mirror the real renderer's shape — `_build_rss_xml` emits the XML
    declaration, then a newline, then the tree. That newline is what the
    CRLF-vs-LF case turns on, so the fixture must carry it."""
    items = "".join(
        f"<item><title>ep {i}</title><guid>g-{i}</guid></item>" for i in range(n_items)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<rss version="2.0"><channel>{items}</channel></rss>'
    )


@pytest.mark.parametrize("n", [0, 1, 71, 100])
def test_count_feed_items(n: int) -> None:
    assert media_feed_rebuild.count_feed_items(_feed(n)) == n


def test_count_feed_items_handles_none_and_garbage() -> None:
    """A missing or unparseable published object counts as zero, never raises —
    the caller treats that as drift and republishes."""
    assert media_feed_rebuild.count_feed_items(None) == 0
    assert media_feed_rebuild.count_feed_items("not xml at all") == 0


def test_count_feed_items_ignores_itunes_prefixed_tags() -> None:
    """``<itunes:image>`` and friends must not be miscounted as ``<item>``."""
    xml = (
        '<?xml version="1.0"?><rss><channel>'
        '<itunes:image href="x"/><itunes:owner/>'
        "<item><title>only one</title></item>"
        "</channel></rss>"
    )
    assert media_feed_rebuild.count_feed_items(xml) == 1


# ---------------------------------------------------------------------------
# reconcile_feed — the convergence loop
# ---------------------------------------------------------------------------


def _patch_transport(
    rendered: str | None, published: str | None, *, rendered_status: int = 200,
):
    """Patch the rendered-feed GET + the authoritative R2 read/write.

    ``rendered=None`` simulates a totally unreachable worker (the GET itself
    raises). ``rendered_status`` != 2xx simulates a worker that answered but
    with an error status — ``rendered`` is then the error body (e.g. an
    HTTPException's JSON detail), which the real fetch discards.

    Returns ``(context_manager_factory, upload_mock)``.
    """
    upload = AsyncMock(return_value="https://r2.test/podcast/feed.xml")
    r2 = MagicMock()
    r2.upload_to_r2 = upload
    r2.get_object_text = AsyncMock(return_value=published)

    if rendered is None:
        client_patch = patch("httpx.AsyncClient", side_effect=RuntimeError("worker down"))
    else:
        client_patch = patch(
            "httpx.AsyncClient",
            return_value=_mock_httpx_client(rendered, status_code=rendered_status),
        )

    return client_patch, patch(
        "poindexter.services.r2_upload_service.R2UploadService", return_value=r2
    ), upload


@pytest.mark.asyncio
async def test_reconcile_in_sync_does_not_upload() -> None:
    """Rendered == published: nothing to do. The steady state must be a pure
    read, so the watchdog costs one query + one GET per cycle, not an R2 write."""
    sc = _site_config()
    body = _feed(100)
    cp, rp, upload = _patch_transport(rendered=body, published=body)
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is False
    assert res.healed is False
    assert (res.rendered_items, res.published_items) == (100, 100)
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_uploads_when_published_feed_is_behind() -> None:
    """The bug this job exists for: R2 held 71 episodes while the DB was
    eligible for 100 (2026-07-18). Drift must republish the rendered body."""
    sc = _site_config()
    rendered = _feed(100)
    cp, rp, upload = _patch_transport(rendered=rendered, published=_feed(71))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is True
    assert res.healed is True
    assert (res.rendered_items, res.published_items) == (100, 71)
    upload.assert_awaited_once()
    assert upload.await_args.args[1] == "podcast/feed.xml"


@pytest.mark.asyncio
async def test_reconcile_ignores_crlf_only_differences() -> None:
    """Found on live prod 2026-07-18: the published video/feed.xml carries CRLF
    (written at some point by a Windows-host writer doing text-mode newline
    translation) while the container renders LF. Same 64 guids, same content,
    2 bytes apart.

    A raw byte-compare calls that drift forever — a pointless R2 write every 15
    minutes plus a recurring Discord finding, which is exactly the phantom-drift
    failure this module's docstring warns about. Compare newline-insensitively.
    """
    sc = _site_config()
    body = _feed(64)
    crlf = body.replace("\n", "\r\n")
    # Exactly the production shape: 2 bytes apart, same content.
    assert crlf != body and len(crlf) == len(body) + 1
    cp, rp, upload = _patch_transport(rendered=body, published=crlf)
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is False
    assert res.healed is False
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_ignores_trailing_whitespace_differences() -> None:
    sc = _site_config()
    body = _feed(10)
    cp, rp, upload = _patch_transport(rendered=body, published=body + "\n\n  ")
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is False
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_still_catches_real_drift_under_crlf() -> None:
    """Newline-insensitivity must not blind the check to actual content drift."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(
        rendered=_feed(72), published=_feed(71).replace("\n", "\r\n"),
    )
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is True
    assert res.healed is True
    assert (res.rendered_items, res.published_items) == (72, 71)
    upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_publishes_when_object_absent() -> None:
    """No published object yet (fresh install / deleted key) — bootstrap it."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(3), published=None)
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.drifted is True
    assert res.healed is True
    upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_never_clobbers_when_render_fails() -> None:
    """If the worker route is unreachable we have no truth to publish. Leaving
    the existing feed alone is strictly safer than overwriting it."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=None, published=_feed(100))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.healed is False
    assert res.error is not None
    # Unreachable is not the same failure as a non-2xx response — no status
    # code to report, and (per test_reconcile_is_non_fatal_on_unexpected_error
    # and the emit_finding call sites below) this must not be escalated.
    assert res.status_code is None
    assert res.refused is False
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_refuses_and_reports_a_non_2xx_render() -> None:
    """THE bug this change fixes for the convergence loop.

    A 503 (storage_public_url unset) or a 500 (site_url missing/unhandled
    error) is not a render, even though the body may still be non-empty JSON.
    Uploading it would publish an error body to Apple/Spotify as the feed.
    Unlike an unreachable worker, this DOES set status_code/refused, so the
    job escalates it (see test_media_feed_reconciliation_job.py) rather than
    silently reporting "unreachable".
    """
    sc = _site_config()
    cp, rp, upload = _patch_transport(
        rendered='{"detail": "storage_public_url not configured"}',
        published=_feed(100),
        rendered_status=503,
    )
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.refused is True
    assert res.healed is False
    assert res.status_code == 503
    assert res.error is not None and "503" in res.error
    # The currently-published count is still surfaced for the finding body,
    # even though there was no valid render to compare it against.
    assert res.published_items == 100
    assert res.rendered_items == 0
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_non_2xx_reports_zero_published_when_object_absent() -> None:
    """A fresh install with no published object yet AND a broken route — the
    published-item count in the escalation must not explode on a missing key."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(
        rendered="Internal Server Error", published=None, rendered_status=500,
    )
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "video")
    assert res.refused is True
    assert res.status_code == 500
    assert res.published_items == 0
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_refuses_to_publish_an_empty_feed_over_a_full_one() -> None:
    """THE load-bearing guard.

    ``podcast_feed`` swallows its own DB error and renders a *valid* zero-item
    feed. A naive convergence loop would treat that as truth and wipe every
    episode off Apple/Spotify — turning a staleness bug into an outage. A
    collapse past ``media_feed_reconcile_max_shrink`` must refuse and escalate.
    """
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(0), published=_feed(100))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.refused is True
    assert res.healed is False
    assert (res.rendered_items, res.published_items) == (0, 100)
    # A shrink refusal is a 2xx render, just one the guard distrusts — unlike
    # a non-2xx refusal, there's no HTTP status to report.
    assert res.status_code is None
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_allows_a_shrink_within_tolerance() -> None:
    """An operator un-publishing one post is a legitimate shrink — the guard
    must not wedge the feed for ordinary edits."""
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(99), published=_feed(100))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.refused is False
    assert res.healed is True
    upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_shrink_tolerance_is_configurable() -> None:
    sc = MagicMock()
    sc.get.side_effect = lambda k, d=None: {
        "internal_api_base_url": "http://worker.test:8002",
        "media_feed_reconcile_max_shrink": "50",
    }.get(k, d)
    cp, rp, upload = _patch_transport(rendered=_feed(60), published=_feed(100))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    # 40-item shrink is inside the widened tolerance → publish.
    assert res.refused is False
    upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_routes_video_to_the_video_surface() -> None:
    sc = _site_config()
    cp, rp, upload = _patch_transport(rendered=_feed(5), published=_feed(1))
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(sc, "video")
    assert res.medium == "video"
    assert upload.await_args.args[1] == "video/feed.xml"


@pytest.mark.asyncio
async def test_reconcile_rejects_a_medium_with_no_feed_surface() -> None:
    """``video_short`` goes to YouTube Shorts, not RSS. Fail loud rather than
    silently reconciling nothing (``feedback_no_silent_defaults``)."""
    sc = _site_config()
    with pytest.raises(ValueError, match="video_short"):
        await media_feed_rebuild.reconcile_feed(sc, "video_short")


@pytest.mark.asyncio
async def test_reconcile_is_non_fatal_on_unexpected_error() -> None:
    """A watchdog must never crash the scheduler cycle."""
    sc = _site_config()
    with patch.object(
        media_feed_rebuild, "_fetch_rendered_feed",
        new=AsyncMock(side_effect=RuntimeError("boom")),
    ):
        res = await media_feed_rebuild.reconcile_feed(sc, "podcast")
    assert res.healed is False
    assert res.error is not None


# ---------------------------------------------------------------------------
# same_episodes — was an episode missing, or did only its text change?
# ---------------------------------------------------------------------------


def _episodes(*items: tuple[str, str, str]) -> str:
    return "<rss><channel>" + "".join(
        f'<item><title>{title}</title><guid isPermaLink="false">{guid}</guid>'
        f'<enclosure url="{url}" type="audio/mpeg" length="9"/></item>'
        for guid, url, title in items
    ) + "</channel></rss>"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("published", "same"),
    [
        # Only the wording moved (the 2026-12-24 deploy).
        (_episodes(("a", "u/a", "old text"), ("b", "u/b", "B")), True),
        # Equal counts, different episode: a real missed rebuild.
        (_episodes(("a", "u/a", "A"), ("c", "u/c", "C")), False),
        # Equal episodes, but one still plays the file it was re-rendered from.
        (_episodes(("a", "u/a-old", "A"), ("b", "u/b", "B")), False),
        (_episodes(("a", "u/a", "A")), False),
        # An item that cannot be identified is never called the same.
        ("<rss><item><title>A</title></item><item><title>B</title></item></rss>", False),
        (None, False),
    ],
)
async def test_reconcile_tells_text_changes_from_missing_episodes(
    published: str | None, same: bool,
) -> None:
    rendered = _episodes(("a", "u/a", "A"), ("b", "u/b", "B"))
    cp, rp, upload = _patch_transport(rendered=rendered, published=published)
    with cp, rp:
        res = await media_feed_rebuild.reconcile_feed(_site_config(), "podcast")
    assert res.drifted is True
    assert res.healed is True
    assert res.same_episodes is same
    upload.assert_awaited_once()
