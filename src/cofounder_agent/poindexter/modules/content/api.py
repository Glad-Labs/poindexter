"""Public surface of the ``content`` module.

Substrate code imports content symbols from **here only** — never directly
from internal submodules (``modules.content.stages.*``,
``modules.content.atoms.*``, etc.).  This single file is the planned
thin-adapter boundary described in CLAUDE.md and tracked as
Glad-Labs/poindexter#712.

Rerouted imports (11 executable imports across 9 substrate files):

1. ``main.py`` → ``UnifiedQualityService`` from ``quality_service``
2. ``services/post_pipeline_actions.py`` → ``evaluate`` (gate evaluate) from
   ``auto_publish_gate``
3. ``services/post_pipeline_actions.py`` → ``auto_publish_task``,
   ``get_auto_publish_threshold`` from ``auto_publish``
4. ``services/post_pipeline_actions.py`` → ``MultiModelQA`` from
   ``multi_model_qa``
5. ``services/publish_service.py`` → ``record_post_approve_metrics`` from
   ``auto_publish_gate``
6. ``services/deepeval_rails.py`` → ``content_validator`` module (whole module,
   aliased as ``cv``); also uses pattern constants directly on the module object
7. ``services/guardrails_rails.py`` → ``content_validator`` module (whole module,
   aliased as ``cv``); also uses pattern constants directly on the module object
8. ``services/research_context.py`` → ``InternalLinkCoherenceFilter``,
   ``LinkCandidate`` from ``internal_link_coherence``
9. ``services/topic_proposal_service.py`` → ``build_topic_decision_artifact``
   from ``topic_decision_artifact``
10. ``services/pipeline_templates/__init__.py`` → ``narrate_bundle`` module
    (whole module, aliased as ``_narrate_atom``)
11. ``services/social_drafts.py`` → ``generate_social_drafts`` (lazy import
    inside ``reconcile_missing_drafts``, to avoid a circular import — the
    atom already imports ``SocialDraftsService`` at module level) from
    ``atoms.social_generate_drafts``

Out-of-scope — 3 string-path registries that reference content paths as
**strings** for ``importlib.import_module``/walk-root discovery.  These
cannot be rerouted through ``api.py`` because they use dynamic imports at
runtime, not Python import statements:

- ``plugins/registry.py`` ``_SAMPLES`` → 14 ``modules.content.stages.*`` paths
- ``services/atom_registry.py`` → ``modules.content.atoms`` walk-root
- ``services/http_client.py`` ``WIRED_HTTP_CLIENT_MODULES`` → 2 content paths

Rerouting those would require every content stage/atom to have a canonical
alias re-exported here AND the registries to be updated to use string paths
pointing into this file — a larger refactor tracked separately.

IMPORTANT: Do NOT import from substrate (``services.*``, ``plugins.*``, etc.)
in this file.  Content-to-substrate calls happen through the DI seams already
in place (constructor injection, context dict, etc.).  Circular imports are
prevented by keeping this file a pure re-export shim.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# content_validator (also used as a whole-module alias ``cv``)
# ---------------------------------------------------------------------------
from poindexter.modules.content import content_validator  # noqa: F401 — whole-module alias

# ---------------------------------------------------------------------------
# atoms.narrate_bundle (also used as a whole-module alias ``_narrate_atom``)
# ---------------------------------------------------------------------------
from poindexter.modules.content.atoms import narrate_bundle  # noqa: F401 — whole-module alias

# ---------------------------------------------------------------------------
# atoms._scaffold_helpers — producer-side strip, paired with the detector above
# ---------------------------------------------------------------------------
from poindexter.modules.content.atoms._scaffold_helpers import (
    strip_leaked_planning_scaffold as strip_leaked_planning_scaffold,
)

# ---------------------------------------------------------------------------
# atoms.social_generate_drafts
# ---------------------------------------------------------------------------
from poindexter.modules.content.atoms.social_generate_drafts import (
    run as generate_social_drafts,
)

# ---------------------------------------------------------------------------
# auto_publish
# ---------------------------------------------------------------------------
from poindexter.modules.content.auto_publish import (
    auto_publish_task as auto_publish_task,
)
from poindexter.modules.content.auto_publish import (
    get_auto_publish_threshold as get_auto_publish_threshold,
)
from poindexter.modules.content.auto_publish import (
    veto_auto_publish as veto_auto_publish,
)

# ---------------------------------------------------------------------------
# auto_publish_gate
# ---------------------------------------------------------------------------
from poindexter.modules.content.auto_publish_gate import (
    AutoPublishDecision as AutoPublishDecision,
)
from poindexter.modules.content.auto_publish_gate import (
    evaluate as evaluate_auto_publish_gate,
)
from poindexter.modules.content.auto_publish_gate import (
    record_post_approve_metrics as record_post_approve_metrics,
)
from poindexter.modules.content.content_validator import (
    ValidationIssue as ValidationIssue,
)
from poindexter.modules.content.content_validator import (
    ValidationResult as ValidationResult,
)
from poindexter.modules.content.content_validator import (
    has_planning_dump as has_planning_dump,
)
from poindexter.modules.content.content_validator import (
    validate_content as validate_content,
)

# ---------------------------------------------------------------------------
# image_rebuild_service
# ---------------------------------------------------------------------------
from poindexter.modules.content.image_rebuild_service import (
    enqueue_image_rebuild as enqueue_image_rebuild,
)

# ---------------------------------------------------------------------------
# internal_link_coherence
# ---------------------------------------------------------------------------
from poindexter.modules.content.internal_link_coherence import (
    InternalLinkCoherenceFilter as InternalLinkCoherenceFilter,
)
from poindexter.modules.content.internal_link_coherence import (
    LinkCandidate as LinkCandidate,
)

# ---------------------------------------------------------------------------
# multi_model_qa
# ---------------------------------------------------------------------------
from poindexter.modules.content.multi_model_qa import (
    MultiModelQA as MultiModelQA,
)
from poindexter.modules.content.multi_model_qa import (
    MultiModelResult as MultiModelResult,
)
from poindexter.modules.content.multi_model_qa import (
    ReviewerResult as ReviewerResult,
)
from poindexter.modules.content.multi_model_qa import (
    build_review_excerpt as build_review_excerpt,
)
from poindexter.modules.content.multi_model_qa import (
    format_qa_feedback_from_reviews as format_qa_feedback_from_reviews,
)

# ---------------------------------------------------------------------------
# post_edit_service
# ---------------------------------------------------------------------------
from poindexter.modules.content.post_edit_service import (
    EditResult as EditResult,
)
from poindexter.modules.content.post_edit_service import (
    PostEditService as PostEditService,
)

# ---------------------------------------------------------------------------
# posts_service
# ---------------------------------------------------------------------------
from poindexter.modules.content.posts_service import (
    PostsService as PostsService,
)

# ---------------------------------------------------------------------------
# quality_service
# ---------------------------------------------------------------------------
from poindexter.modules.content.quality_service import (
    UnifiedQualityService as UnifiedQualityService,
)

# ---------------------------------------------------------------------------
# short_hook_repair — one corrective LLM call for a Short's opening line.
# Reached by ``services.youtube_metadata_sync`` so a Short rendered before the
# script-time gate existed can still get a hook worth titling with.
# ---------------------------------------------------------------------------
from poindexter.modules.content.short_hook_repair import repair_short_hook  # noqa: E402

# ---------------------------------------------------------------------------
# snippet_repair — the publish-time choice of ``posts.seo_title``.
# ---------------------------------------------------------------------------
from poindexter.modules.content.snippet_repair import (  # noqa: E402
    choose_seo_title as choose_seo_title,
)

# ---------------------------------------------------------------------------
# topic_decision_artifact
# ---------------------------------------------------------------------------
from poindexter.modules.content.topic_decision_artifact import (
    build_topic_decision_artifact as build_topic_decision_artifact,
)

__all__ = [
    # quality_service
    "UnifiedQualityService",
    # auto_publish_gate
    "AutoPublishDecision",
    "evaluate_auto_publish_gate",
    "record_post_approve_metrics",
    # auto_publish
    "auto_publish_task",
    "get_auto_publish_threshold",
    # multi_model_qa
    "MultiModelQA",
    "ReviewerResult",
    "MultiModelResult",
    "format_qa_feedback_from_reviews",
    "build_review_excerpt",
    # content_validator
    "content_validator",
    "validate_content",
    "ValidationResult",
    "ValidationIssue",
    "has_planning_dump",
    # atoms._scaffold_helpers
    "strip_leaked_planning_scaffold",
    # internal_link_coherence
    "InternalLinkCoherenceFilter",
    "LinkCandidate",
    # topic_decision_artifact
    "build_topic_decision_artifact",
    # atoms.narrate_bundle
    "narrate_bundle",
    # short_hook_repair
    "repair_short_hook",
    # snippet_repair
    "choose_seo_title",
    # atoms.social_generate_drafts
    "generate_social_drafts",
    # posts_service
    "PostsService",
    # post_edit_service
    "PostEditService",
    "EditResult",
    # image_rebuild_service
    "enqueue_image_rebuild",
]
