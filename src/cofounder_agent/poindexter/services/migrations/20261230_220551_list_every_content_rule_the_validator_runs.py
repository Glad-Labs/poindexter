"""Migration 20261230_220551_list_every_content_rule_the_validator_runs: add the content rules that had no row

``validate_content`` runs eleven rules that ``content_validator_rules`` never
listed. A rule with no row counts as enabled, so they ran, but ``poindexter
validators`` could not show them or turn one off.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: name -> (severity, description)
RULES = {
    "anonymous_authority": ("warning", "Claims credited to nobody in particular ('experts say', 'studies show')."),
    "banned_transition_opener": ("warning", "Too many sentences opening with a stock transition ('Furthermore', 'Moreover')."),
    "buzzword_density": ("warning", "Too many different stock AI words in one article ('delve', 'tapestry')."),
    "citation_artifact": ("warning", "Academic-style citations that link to nothing ('[3]', '(Smith, 2021)')."),
    "internal_path_leak": ("warning", "Internal store references in the text ('[memory/...]')."),
    "leaked_path_token": ("warning", "Source file paths or identifiers of this project in the text."),
    "leaked_planning_scaffold": ("error", "The writer's outline and echoed instructions left in the article."),
    "orphaned_attribution": ("warning", "A sentence that lost the source it was quoting ('points out that ...')."),
    "placeholder_citation": ("error", "A citation label or link target that was never filled in."),
    "planning_dump": ("error", "An article that opens with the writer's planning notes."),
    "prompt_leak": ("error", "The writer's instructions left in the article."),
}


async def up(pool) -> None:
    """Add the missing rows, enabled, which is how they already behave."""
    async with pool.acquire() as conn:
        added = await conn.fetch(
            "INSERT INTO content_validator_rules (name, severity, description) "
            "SELECT * FROM unnest($1::text[], $2::text[], $3::text[]) "
            "ON CONFLICT (name) DO NOTHING RETURNING name",
            list(RULES), [s for s, _ in RULES.values()], [d for _, d in RULES.values()],
        )
    logger.info("Migration list_every_content_rule_the_validator_runs: %d row(s) added", len(added))
