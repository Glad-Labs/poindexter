"""Escaping shared by the scripts that generate published docs pages.

The docs site parses every page as MDX. In generated text (a docstring's first
line, a setting's description, a command's help) a bare ``<tag>`` is an unclosed
element and a ``{`` opens a JavaScript expression: the page fails to build and
the site serves a 404 for it. Three generated pages did exactly that until
2026-12-23 (``scripts/ci/docs_mdx_safety_lint.py`` has the story).
"""

from __future__ import annotations

_ESCAPES = {"<": "&lt;", ">": "&gt;", "{": "&#123;", "}": "&#125;"}


def mdx_safe(text: str) -> str:
    """``text`` with MDX-significant characters escaped outside code spans.

    Text between a matched pair of backticks is left alone. An unmatched
    trailing backtick (a description truncated mid-span) is literal in
    Markdown, so what follows it is prose and is escaped too.
    """
    parts = text.split("`")
    if len(parts) % 2 == 0:  # odd number of backticks: the last one is literal
        parts[-2:] = [parts[-2] + "`" + parts[-1]]
        literal_tail = True
    else:
        literal_tail = False
    for i in range(0, len(parts), 2):
        segment = parts[i]
        if literal_tail and i == len(parts) - 1:
            head, tick, tail = segment.rpartition("`")
            for raw, escaped in _ESCAPES.items():
                head = head.replace(raw, escaped)
                tail = tail.replace(raw, escaped)
            parts[i] = head + tick + tail
            continue
        for raw, escaped in _ESCAPES.items():
            segment = segment.replace(raw, escaped)
        parts[i] = segment
    return "`".join(parts)
