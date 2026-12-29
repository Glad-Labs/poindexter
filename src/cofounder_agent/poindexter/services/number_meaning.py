"""Does each number in a published line still measure what its source says it measures?

Code can check that a number appears in the source. It cannot check what the
number counts. A news Short's narration said "Mexico's exports to the US topped
$600 billion" and "its AI server exports passed its vehicle exports"; its
title, which passed every code check, said "Mexico AI Server Exports Hit Record
$600 Billion Mark" (2026-12-28).

So a second model reads the finished line against its source and says, per
number, what each side measures. Two parts of the prompt carry the result, both
measured with the production judge (qwen3-vl:30b) on the 80 stored Short titles
and 28 deliberately broken ones:

* It quotes the source sentence before it compares. Without the quote it caught
  19 of the 28; with it, 25.
* It is asked about the numbers only. Asked whether the title was "wrong", it
  also caught the broken ones but flagged four good titles over their wording.

On the stored titles it found three real errors: the one above, a live "CoWoS
price hike could raise AI hardware costs 20%" (the 20% is the price of the
packaging step), and "boosts AMD Zen speed 8%" for certain memory operations. It
raised one false alarm, which costs a retry. So it lowers the risk and does not
remove it.

Any failure to get a verdict passes the line. This check sits on top of the
code checks that a line has already met.
"""

from __future__ import annotations

import json
import re
from typing import Any

from poindexter.services.logger_config import get_logger

logger = get_logger(__name__)

SOURCE_MAX_CHARS_DEFAULT = 24_000
#: Room for a quoted sentence per number; a reply cut short is no verdict.
MAX_TOKENS = 700

_DIGITS_RE = re.compile(r"\d[\d,.]*")


def _digits(text: Any) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _DIGITS_RE.findall(str(text or ""))}


def mismatches(raw: str, line: str) -> list[dict[str, str]]:
    """The numbers in ``line`` the judge says measure something else in the source.

    Dropped: digits inside a name, a number that is not in ``line`` at all (the
    judge wandered into the source), and one whose two sides read the same.
    """
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return []
    try:
        data = json.loads(raw[start:end + 1])
    except ValueError:
        return []
    entries = data.get("numbers") if isinstance(data, dict) else None
    shown = _digits(line)
    found = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("same") is not False:
            continue
        if entry.get("is_name") is True:
            continue
        number = " ".join(str(entry.get("number") or "").split())
        here = " ".join(str(entry.get("line_measures") or "").split())
        there = " ".join(str(entry.get("source_measures") or "").split())
        if not _digits(number) or not _digits(number) <= shown:
            continue
        if not there or here.lower() == there.lower():
            continue
        found.append({"number": number, "line_says": here, "source_says": there})
    return found


async def misused_number(
    line: str,
    *,
    source: str,
    pool: Any,
    model: str,
    phase: str,
    max_source_chars: int = SOURCE_MAX_CHARS_DEFAULT,
    timeout_s: float = 90.0,
    task_id: str | None = None,
) -> str:
    """Why ``line`` misuses a number, worded for a corrective retry, else ``""``. Never raises."""
    if not _digits(line) or not model or not (source or "").strip():
        return ""
    from poindexter.services.llm_providers.dispatcher import dispatch_complete
    from poindexter.services.prompt_manager import get_prompt_manager
    from poindexter.utils.exception_format import describe_exception

    kwargs: dict[str, Any] = {"task_id": task_id} if task_id else {}
    try:
        prompt = get_prompt_manager().get_prompt(
            "video.number_meaning", line=line, source=" ".join(source.split())[:max_source_chars],
        )
        completion = await dispatch_complete(
            pool, [{"role": "user", "content": prompt}], model, tier="standard", phase=phase,
            temperature=0.0, max_tokens=MAX_TOKENS, timeout_s=timeout_s, think=False,
            response_format={"type": "json_object"}, **kwargs,
        )
    except Exception as exc:  # noqa: BLE001 — no verdict is not a verdict against the line
        logger.warning("[number_meaning] no verdict on %r (%s)", line[:80], describe_exception(exc))
        return ""
    found = mismatches(getattr(completion, "text", "") or "", line)
    if not found:
        return ""
    logger.info("[number_meaning] %r misuses %s", line[:120], found)
    return "; ".join(
        f"{m['number']} in the source is: {m['source_says'].rstrip('.')}. The line uses it as: "
        f"{m['line_says'].rstrip('.')}" for m in found
    )


__all__ = ["SOURCE_MAX_CHARS_DEFAULT", "mismatches", "misused_number"]
