"""Compose, re-roll or hand-write videos' thumbnails; upload the stored ones.

Long videos by default; ``shorts=True`` does the same for Shorts and their
vertical ``video_short_thumbnail`` (2026-10-13), whose words are the long
thumbnail's hook unless ``hook`` sets them.

The render step (``media.render_thumbnail``) covers every video rendered from
2026-09-25 on. The videos already on the channel were uploaded with
YouTube's own frame, and a thumbnail can be set on a published video, so this
closes that gap. It is also the operator's lever on any single video:

Two passes, so what is uploaded is exactly what the operator looked at:

- **Dry run** (default) composes a thumbnail for each published long video
  that has none and stores it as its ``video_thumbnail`` asset. That is a
  LOCAL write; nothing leaves the machine. It reports every path to review.
  ``recompose`` re-rolls stored ones. Naming ONE video (``selector``) also
  reaches a video still awaiting approval, and ``hook`` sets that video's
  text by hand instead of the model's; approval then uploads that stored
  thumbnail with the video (``media_distribute`` sends the latest one).
- **Apply** uploads the stored thumbnail of each video whose thumbnail is not
  yet set on YouTube. It never recomposes, because a second model call could
  write different text from what was reviewed. A video with no stored
  thumbnail is composed and uploaded in one go, and the operator's
  ``--apply`` is the approval.

``thumbnails.set`` needs only the upload scope. A 403 is reported with the
channel-verification fix (``describe_thumbnail_error``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from poindexter.services.logger_config import get_logger
from poindexter.services.publish_adapters.youtube import is_quota_exhausted

logger = get_logger(__name__)

# One row per task (a re-rendered task holds several ``video`` rows): the one
# on YouTube if any, else the latest. $1 = also include videos not yet on
# YouTube, which only a single-video selection asks for. $2 = the video's
# asset type, $3 = its thumbnail's.
_VIDEOS_SQL = """
SELECT * FROM (
  SELECT DISTINCT ON (ma.task_id)
         ma.task_id::text AS task_id,
         ma.storage_path AS video_path,
         COALESCE(ma.platform_video_ids->>'youtube', '') AS video_id,
         p.id::text AS post_id, p.slug, COALESCE(p.title, ma.title) AS title,
         pt.niche_slug,
         th.storage_path AS thumbnail_path,
         th.metadata->'youtube'->>'status' AS thumbnail_status,
         ma.created_at
    FROM media_assets ma
    LEFT JOIN posts p ON p.metadata->>'pipeline_task_id' = ma.task_id::text
    LEFT JOIN pipeline_tasks pt ON pt.task_id::text = ma.task_id::text
    LEFT JOIN LATERAL (
          SELECT t.storage_path, t.metadata FROM media_assets t
           WHERE t.task_id = ma.task_id AND t.type = $3
           ORDER BY t.created_at DESC LIMIT 1
    ) th ON true
   WHERE ma.type = $2 AND ma.task_id IS NOT NULL
     AND ($1::boolean OR COALESCE(ma.platform_video_ids->>'youtube', '') <> '')
   ORDER BY ma.task_id,
            (COALESCE(ma.platform_video_ids->>'youtube', '') <> '') DESC,
            ma.created_at DESC
) v
ORDER BY created_at DESC
"""

_TASK_CONTEXT_SQL = """
SELECT stage_data->'task_metadata'->'video_shot_list' AS shot_list,
       stage_data->'task_metadata'->>'video_long_script' AS script
  FROM pipeline_versions
 WHERE task_id::text = $1
 ORDER BY version DESC LIMIT 1
"""

QUOTA_NOT_TRIED = (
    "not tried — the day's YouTube API quota is used up "
    "(resets at midnight Pacific); re-run then"
)


@dataclass
class ThumbnailOutcome:
    video_id: str
    title: str
    action: str
    path: str = ""
    hook: str = ""
    background: str = ""
    error: str = ""
    task_id: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.error)


def _matches(row: dict[str, Any], selector: str | None) -> bool:
    if not selector:
        return True
    return selector in (row.get("post_id"), row.get("task_id"), row.get("video_id"), row.get("slug"))


#: (video asset type, thumbnail asset type, durable file suffix) per kind.
_KIND = {
    False: ("video", "video_thumbnail", "_thumbnail"),
    True: ("video_short", "video_short_thumbnail", "_short_thumbnail"),
}


async def _compose_and_store(
    pool: Any, site_config: Any, row: dict[str, Any], hook_text: str | None = None,
    *, shorts: bool = False,
) -> tuple[str, dict[str, Any], str]:
    """Compose this video's thumbnail and store it as its asset. ``(path, meta, error)``.

    ``hook_text`` is text the operator wrote; it replaces the model's (for a
    Short, the long thumbnail's).
    """
    from poindexter.services.video_service import VIDEO_DIR
    from poindexter.services.video_thumbnail import (
        compose_short_thumbnail,
        compose_video_thumbnail,
        store_thumbnail_asset,
    )

    _video_type, thumb_type, suffix = _KIND[shorts]
    task_id = row["task_id"]
    if shorts:
        # Only a Short with no long video needs these: they are what its own
        # hook is written from.
        from poindexter.services.short_package import load_short_context, load_short_package

        package = await load_short_package(pool, task_id)
        result = await compose_short_thumbnail(
            task_id=task_id, pool=pool, site_config=site_config,
            video_path=str(row.get("video_path") or ""), hook_text=hook_text,
            title=package.title if package else "",
            summary=package.description if package else "",
            source_text=(await load_short_context(pool, task_id))["script"],
            niche_slug=row.get("niche_slug") or None,
        )
        if result is None:
            return "", {}, "compose failed (video_short_thumbnail_enabled off, or chromium returned nothing)"
        meta = {
            "hook": result.hook, "hook_note": "set by operator" if hook_text else result.hook_note,
            "background": result.background, "size_bytes": result.size_bytes,
            "composed_by": "youtube thumbnails backfill",
        }
        asset_id = await store_thumbnail_asset(
            pool, task_id=task_id, src_path=result.path, meta=meta,
            post_id=row.get("post_id") or None, video_dir=VIDEO_DIR, video_recorded_now=True,
            asset_type=thumb_type,
        )
        if not asset_id:
            return "", meta, "could not store the thumbnail asset"
        return str(VIDEO_DIR / f"{task_id}{suffix}.jpg"), meta, ""

    shot_list: Any = None
    script = ""
    try:
        ctx = await pool.fetchrow(_TASK_CONTEXT_SQL, task_id)
        if ctx is not None:
            shot_list = ctx["shot_list"]
            if isinstance(shot_list, str):
                shot_list = json.loads(shot_list)
            script = str(ctx["script"] or "")
    except Exception as exc:  # noqa: BLE001 — context only sharpens the result
        logger.warning(
            "[thumbnail_backfill] render context lookup failed for %s (%s) — composing "
            "without the shot list and narration", task_id, exc,
        )
    result = await compose_video_thumbnail(
        task_id=task_id, pool=pool, site_config=site_config,
        video_path=str(row.get("video_path") or ""),
        shot_list=shot_list if isinstance(shot_list, dict) else None,
        source_text=script, niche_slug=row.get("niche_slug") or None,
        hook_text=hook_text,
    )
    if result is None:
        return "", {}, "compose failed (video_thumbnail_enabled off, or chromium returned nothing)"
    meta = {
        "hook": result.hook, "hook_note": result.hook_note,
        "background": result.background, "size_bytes": result.size_bytes,
        "composed_by": "youtube thumbnails backfill",
    }
    asset_id = await store_thumbnail_asset(
        pool, task_id=task_id, src_path=result.path, meta=meta,
        post_id=row.get("post_id") or None, video_dir=VIDEO_DIR, video_recorded_now=True,
    )
    if not asset_id:
        return "", meta, "could not store the thumbnail asset"
    return str(VIDEO_DIR / f"{task_id}_thumbnail.jpg"), meta, ""


async def _stamp(pool: Any, task_id: str, video_id: str, status: str, *, shorts: bool = False) -> None:
    import time

    stamp = {"video_id": video_id, "status": status[:400], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    await pool.execute(
        "UPDATE media_assets SET metadata = COALESCE(metadata, '{}'::jsonb) "
        "|| jsonb_build_object('youtube', $2::jsonb) "
        "WHERE task_id::text = $1 AND type = $3",
        task_id, json.dumps(stamp), _KIND[shorts][1],
    )


async def backfill_youtube_thumbnails(
    pool: Any,
    site_config: Any,
    *,
    selector: str | None = None,
    apply: bool = False,
    recompose: bool = False,
    limit: int | None = None,
    hook: str | None = None,
    shorts: bool = False,
) -> list[ThumbnailOutcome]:
    """Compose (dry run) or upload (apply) long videos' (or Shorts') thumbnails.

    ``recompose`` replaces a stored thumbnail with a fresh one (dry run only;
    apply always uploads what is stored). ``hook`` composes the ONE selected
    video with that text (dry run only). Raises ``ValueError`` on a
    combination that would upload something nobody reviewed.
    """
    hook = (hook or "").strip() or None
    if hook is not None and apply:
        raise ValueError(
            "--hook composes a thumbnail for review; look at it, then run --apply without --hook"
        )
    video_type, thumb_type, _ = _KIND[shorts]
    rows = [dict(r) for r in await pool.fetch(_VIDEOS_SQL, bool(selector), video_type, thumb_type)]
    rows = [r for r in rows if _matches(r, selector)]
    kind = "Short" if shorts else "long video"
    if hook is not None and len(rows) != 1:
        raise ValueError(f"--hook needs --post naming exactly one {kind}; {len(rows)} matched")
    if limit is not None:
        rows = rows[: max(0, limit)]
    adapter = None
    if apply:
        from poindexter.services.publish_adapters.youtube import YouTubePublishAdapter

        adapter = YouTubePublishAdapter(site_config=site_config)

    outcomes: list[ThumbnailOutcome] = []
    quota_spent = False
    for row in rows:
        task_id = str(row["task_id"])
        video_id, title = str(row.get("video_id") or ""), str(row.get("title") or task_id)
        path = str(row.get("thumbnail_path") or "")
        status = str(row.get("thumbnail_status") or "")
        have = bool(path) and os.path.exists(path)

        if not apply:
            if have and not recompose and hook is None:
                outcomes.append(ThumbnailOutcome(
                    video_id, title, f"stored ({status or 'not uploaded'})", path, task_id=task_id,
                ))
                continue
            new_path, meta, error = await _compose_and_store(pool, site_config, row, hook, shorts=shorts)
            done = (
                "composed — review, then --apply" if video_id
                else "composed — uploads with the video when you approve it"
            )
            outcomes.append(ThumbnailOutcome(
                video_id, title, done if not error else "compose failed",
                new_path, meta.get("hook", ""), meta.get("background", ""), error, task_id,
            ))
            continue

        if not video_id:
            outcomes.append(ThumbnailOutcome(
                video_id, title, "not on YouTube yet — uploads with the video when you approve it",
                path, task_id=task_id,
            ))
            continue
        if status == "set":
            outcomes.append(ThumbnailOutcome(video_id, title, "already set", path, task_id=task_id))
            continue
        meta: dict[str, Any] = {}
        if not have:
            path, meta, error = await _compose_and_store(pool, site_config, row, shorts=shorts)
            if error:
                outcomes.append(ThumbnailOutcome(video_id, title, "compose failed", error=error, task_id=task_id))
                continue
        if quota_spent:
            outcomes.append(ThumbnailOutcome(video_id, title, QUOTA_NOT_TRIED, path, task_id=task_id))
            continue
        ok, detail = await adapter.set_thumbnail(video_id=video_id, thumbnail_path=path)
        # Every later upload would fail the same way and the day's video
        # uploads need the quota too, so stop uploading (2026-10-18).
        quota_spent = not ok and is_quota_exhausted(detail)
        try:
            await _stamp(pool, task_id, video_id, "set" if ok else f"failed: {detail}", shorts=shorts)
        except Exception as exc:  # noqa: BLE001 — the upload already happened; report, don't undo
            logger.warning("[thumbnail_backfill] stamp failed for %s: %s", video_id, exc)
        outcomes.append(ThumbnailOutcome(
            video_id, title, "uploaded" if ok else "upload failed", path,
            meta.get("hook", ""), meta.get("background", ""), "" if ok else detail, task_id,
        ))
    return outcomes


__all__ = ["ThumbnailOutcome", "backfill_youtube_thumbnails"]
