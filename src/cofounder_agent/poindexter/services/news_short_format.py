"""The news Short show format: a form a model fills in, and a shot list code builds.

A director model invents a new shot list for every story by picking a source
per shot, so every Short looks different and none shows the story's numbers.
A studio that makes a daily Short does not direct each one from scratch. It has
a format, and fills it in.

"The number" is the first format (`docs/architecture/short-show-format.md`):

    1 number card      the figure that is the story, and its source
    2 presenter        who is involved, by company or role, never by a person's name
    3 context card     one comparison that makes the figure mean something, or
                       one fact when the story compares it with nothing
    4 the thing        the story's own picture (else one illustration), with specs
    5 catch card       what is not settled
    6 presenter        a closing line that takes a view

The model's whole job is the form (``news_short.format_number``): six
narration lines and the text for each graphic. :func:`clean_form` checks it in
code, and :func:`build_shot_list` turns a checked form into a shot list of
cards and overlays (``services/short_graphics.py``). The order, the timing and
the pictures are not the model's to choose.

**Every digit on screen and in the narration is in the story's page.** The
script goes through ``news_shorts.clean_script`` like any news Short. The
graphics are stricter than the script check alone: "$22B" must match a
"$22 billion" in the source, at that magnitude, and a bar's length comes from
a number that is in its own label.

**No graphic over the presenter names a person.** A name beside a face reads
as that face's name, and the presenter is nobody in the story. The form lists
the people the story names (``people``), and a tag that carries one is refused
(:func:`person_on_tag`).

A story that does not fit (no figure) makes the model answer
``{"fits": false}``, and the Short is made the old way. So does a form that
still fails its checks after ``news_shorts_format_max_fixes`` corrections: a
plain Short beats a wrong card.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

from poindexter.services import short_graphics as sg
from poindexter.services.logger_config import get_logger
from poindexter.services.settings_defaults import DEFAULTS

logger = get_logger(__name__)

TEMPLATES: tuple[str, ...] = ("number",)
#: ``VideoShotList.director_model`` prefix of a list built here. The director
#: and review stages leave such a list alone.
FORMAT_MODEL_PREFIX = "format:"
PROMPT_VERSION = "number-v3"
LINE_KEYS: tuple[str, ...] = ("line_1", "line_2", "line_3", "line_4", "line_5", "line_6")
_PRESENTER_LINES = ("line_2", "line_6")
_MIN_LINE_WORDS = 4
_MAX_LABELS = 3
# A bar chart of one bar compares nothing, so fewer rows than this is the
# model saying the story has no comparison: shot 3 is then a statement card.
_MIN_COMPARE_ROWS = 2
# Added to every fault in the bars: some comparisons cannot be drawn (a bar of
# zero, one too short to see), and the fact is the way out of all of them.
_FACT_INSTEAD = " (or return an empty compare_rows and put one fact in context_main)"

_MAGNITUDES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
_SUFFIXES = {"k": 10**3, "m": 10**6, "b": 10**9, "t": 10**12}
_NUM = r"\d[\d,]*(?:\.\d+)?"
_MAGNITUDE_WORD_RE = re.compile(rf"(?<![A-Za-z\d])({_NUM})\s*(thousand|million|billion|trillion)\b", re.IGNORECASE)
# "2M", "$22B", "500K": a suffix letter directly after the digits and before a
# word boundary, so "350 MW" and "480 GB" are not read as magnitudes.
_MAGNITUDE_SUFFIX_RE = re.compile(rf"(?<![A-Za-z\d])({_NUM})([KMBT])\b")
# "between $25 and $30 billion", "$25-30B": the magnitude is written once and
# belongs to both ends. "and" makes a range only after "between".
_RANGE_RE = re.compile(
    rf"(?<![A-Za-z\d.,])(?:(between\s+)[$€£]?({_NUM})\s+and\s+|[$€£]?({_NUM})\s*(?:to|-|–|—)\s*)"
    rf"[$€£]?({_NUM})(\s*(?:thousand|million|billion|trillion)\b|[KMBT]\b)",
    re.IGNORECASE,
)
_RANGE_END_MAX = 1000  # "2024 to 2030 billion": a bare number this big is not short for billions
# Byte sizes, capital B only: "Kb" and "Mb" are bits.
_BYTE_UNITS = {"bytes": 1, "KB": 10**3, "MB": 10**6, "GB": 10**9, "TB": 10**12}
_BYTE_SIZE_RE = re.compile(rf"(?<![A-Za-z\d])({_NUM})\s*(bytes|[KMGT]B)\b")
_IMAGE_CREDIT_RE = re.compile(r"\(Image credit:\s*([^)]{2,60})\)", re.IGNORECASE)
_STORY_IMAGE_MAX_BYTES = 8 * 1024 * 1024


class FormError(ValueError):
    """Why a filled-in form cannot be used. The text goes to the corrective retry."""


def _sc(site_config: Any, key: str) -> str:
    default = DEFAULTS[key]
    if site_config is None:
        return default
    try:
        value = site_config.get(key, default)
    except Exception:  # noqa: BLE001  # silent-ok: a settings read falls back to its default
        return default
    return default if value in (None, "") else str(value)


def _sc_int(site_config: Any, key: str) -> int:
    try:
        return int(float(_sc(site_config, key)))
    except ValueError:
        return int(float(DEFAULTS[key]))


def template_for(site_config: Any, story_format: str = "") -> str:
    """The format this Short is made in, or ``""`` for the director's own plan.

    The story's own choice (``news-short --queue --format``) wins over the
    ``news_shorts_format`` setting. An unknown name is no format.
    """
    name = (story_format or "").strip().lower() or _sc(site_config, "news_shorts_format").strip().lower()
    return name if name in TEMPLATES else ""


def line_limits(site_config: Any) -> tuple[int, int]:
    """``(presenter_max_words, line_max_words)`` for the six lines.

    A presenter clip is one take of about 4.8 s, so the two lines said on
    camera are short. The other four are capped too: a card held for longer
    than its line is a still frame, and the pace dies on it.
    """
    presenter_max = max(4, _sc_int(site_config, "news_shorts_format_presenter_max_words"))
    return presenter_max, max(presenter_max, _sc_int(site_config, "news_shorts_format_line_max_words"))


def total_word_bounds(site_config: Any) -> tuple[int, int, int]:
    """``(min, target, max)`` words for the six lines together.

    The news Short's own bounds, held to what six capped lines can reach, so
    the form is never asked for a total its lines are not allowed to add up to.
    """
    from poindexter.services.news_shorts import word_bounds

    minimum, target, maximum = word_bounds(site_config)
    presenter_max, line_max = line_limits(site_config)
    reachable = 2 * presenter_max + (len(LINE_KEYS) - 2) * line_max
    maximum = min(maximum, reachable)
    minimum = min(minimum, maximum)
    return minimum, max(minimum, min(target, maximum - 4)), maximum


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------


def _plain(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.6f}".rstrip("0").rstrip(".")


def _to_float(raw: str) -> float | None:
    try:
        return float(raw.replace(",", "").rstrip("."))
    except ValueError:
        return None


def _spell_out_ranges(text: str) -> str:
    """"$25 to $30 billion" as "25 billion to 30 billion"; anything else unchanged."""

    def both_ends(match: re.Match[str]) -> str:
        low, high, magnitude = match.group(2) or match.group(3), match.group(4), match.group(5)
        low_value, high_value = _to_float(low), _to_float(high)
        if low_value is None or high_value is None or not low_value < high_value or low_value >= _RANGE_END_MAX:
            return match.group(0)
        return f"{low}{magnitude} to {high}{magnitude}"

    return _RANGE_RE.sub(both_ends, text)


def _byte_sizes(text: str) -> dict[str, float]:
    """The byte sizes in ``text``: the number as written -> the size in bytes."""
    out: dict[str, float] = {}
    for match in _BYTE_SIZE_RE.finditer(text):
        value = _to_float(match.group(1))
        if value is not None:
            out[_plain(value)] = round(value * _BYTE_UNITS[match.group(2)], 6)
    return out


def _bars_in_bytes(bars: Any) -> Any:
    """Bars that all show a byte size, each with its value in bytes.

    A bar's value is the number its text shows, but "18.3KB" beside "2,795
    bytes" drawn at 18.3 and 2,795 puts the small one on top. The model gets
    this right (18300) or not; code knows the units, so it does the sum. Any
    bar whose value is neither the number written nor its size in bytes leaves
    the list as it came, for the own-text check to name.
    """
    if not isinstance(bars, list):
        return bars
    sized: list[dict[str, Any]] = []
    for bar in bars:
        if not isinstance(bar, dict):
            return bars
        value = _to_float(str(bar.get("value")))
        size = next(
            (b for n, b in _byte_sizes(str(bar.get("text") or "")).items()
             if value is not None and _plain(value) in (n, _plain(b))),
            None,
        )
        if size is None:
            return bars
        sized.append({**bar, "value": size})
    return sized


def source_numbers(corpus: list[str]) -> set[str]:
    """Every number the source states, plain and at its spoken magnitude.

    "$22 billion" gives ``22`` and ``22000000000``; "two million" gives ``2``
    and ``2000000``. "Between $25 and $30 billion" gives both ends at both
    sizes. A graphic may show any of them.
    """
    from poindexter.services.news_shorts import _NUMBER_WORD_RE, _NUMBER_WORDS, _number_tokens

    text = " ".join(corpus)
    out = set(_number_tokens(text, spelled=True))
    spelled = _NUMBER_WORD_RE.sub(lambda m: _NUMBER_WORDS[m.group(1).lower()], text)
    for match in _MAGNITUDE_WORD_RE.finditer(_spell_out_ranges(spelled)):
        value = _to_float(match.group(1))
        if value is not None:
            out.add(_plain(value * _MAGNITUDES[match.group(2).lower()]))
    for match in _MAGNITUDE_SUFFIX_RE.finditer(_spell_out_ranges(text)):
        value = _to_float(match.group(1))
        if value is not None:
            out.add(_plain(value * _SUFFIXES[match.group(2).lower()]))
    return out


def graphic_numbers(text: str) -> set[str]:
    """Every number a graphic's text shows, as the value it claims.

    "$22B" claims ``22000000000``, not ``22``: on a card the suffix is the
    magnitude. A number with no suffix claims itself.
    """
    from poindexter.services.news_shorts import _number_tokens

    out: set[str] = set()
    rest = _spell_out_ranges(text)
    for pattern, table in ((_MAGNITUDE_SUFFIX_RE, _SUFFIXES), (_MAGNITUDE_WORD_RE, _MAGNITUDES)):
        for match in pattern.finditer(rest):
            value = _to_float(match.group(1))
            if value is not None:
                out.add(_plain(value * table[match.group(2).lower()]))
        rest = pattern.sub(" ", rest)
    return out | _number_tokens(rest)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


# ---------------------------------------------------------------------------
# The form
# ---------------------------------------------------------------------------


@dataclass
class Form:
    """A checked form: six narration lines and the specs of the graphics."""

    template: str
    lines: list[str]
    number: dict[str, Any]
    who: dict[str, Any]
    compare: dict[str, Any]
    thing_name: str
    thing_labels: list[str]
    thing_picture: str
    catch: dict[str, Any]
    close: dict[str, Any]
    source: str

    @property
    def script(self) -> str:
        return " ".join(self.lines)

    def as_metadata(self) -> dict[str, Any]:
        return {
            "template": self.template, "lines": list(self.lines), "number": self.number, "who": self.who,
            "compare": self.compare, "thing_name": self.thing_name, "thing_labels": list(self.thing_labels),
            "thing_picture": self.thing_picture, "catch": self.catch, "close": self.close, "source": self.source,
        }


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def _has_run(words: list[str], run: list[str]) -> bool:
    return any(words[i:i + len(run)] == run for i in range(len(words) - len(run) + 1))


def person_on_tag(text: str, people: list[str], *, companies: str = "") -> str:
    """The first of ``people`` that ``text`` names, or ``""``.

    A full name counts, and so does a surname alone ("Shutsemau, Meta
    engineer"). A surname that is also in ``companies`` (the kicker) is the
    company: "Dell" on a story about Dell is not Michael Dell.
    """
    shown, company_words = _words(text), _words(companies)
    for person in people:
        name = _words(person)
        if not name:
            continue
        if _has_run(shown, name) or (name[-1] in shown and name[-1] not in company_words):
            return person
    return ""


def _json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise FormError("the reply was not a JSON object; return the form as one JSON object and nothing else")
    try:
        data = json.loads(text[start:end + 1])
    except ValueError as exc:
        raise FormError(f"the JSON did not parse ({exc}); return one valid JSON object") from None
    if not isinstance(data, dict):
        raise FormError("the reply was not a JSON object")
    return data


def _line(data: dict[str, Any], key: str) -> str:
    return " ".join(str(data.get(key) or "").split())


def _source_named(source: str, corpus: list[str], url: str) -> bool:
    """Every outlet the credit names appears in the page or in its address."""
    haystack = re.sub(r"[^a-z0-9]", "", (" ".join(corpus) + " " + url).lower())
    names = [w for w in re.findall(r"[A-Za-z][A-Za-z']{3,}", source) if w.lower() not in ("source", "from")]
    return bool(names) and all(re.sub(r"[^a-z0-9]", "", w.lower()) in haystack for w in names)


def _context_spec(data: dict[str, Any]) -> dict[str, Any]:
    """Shot 3's card: the comparison, or one fact when there is nothing to compare.

    A story can have a striking figure and no second one to hold it against
    ("cloned in 20 minutes"). Asked for two bars anyway, the model sent one and
    the Short lost the whole format over it (2026-12-26).
    """
    kicker = data.get("compare_kicker")
    rows = data.get("compare_rows") or []
    if isinstance(rows, list) and len(rows) < _MIN_COMPARE_ROWS and str(data.get("context_main") or "").strip():
        return {
            "kind": "statement", "kicker": kicker, "line": data.get("context_main"),
            "accent": data.get("context_accent"),
        }
    return {"kind": "compare", "kicker": kicker, "rows": _bars_in_bytes(rows)}


def clean_form(raw: str, *, corpus: list[str], url: str, site_config: Any) -> Form | None:
    """The checked form, ``None`` when the model says the story does not fit.

    Raises :class:`FormError` naming the first fault, in words the corrective
    retry can act on.
    """
    from poindexter.services.news_shorts import clean_script

    data = _json_object(raw)
    if data.get("fits") is False:
        return None

    # Every fault is collected and reported together: corrections are few, and
    # a form sent back for its first fault alone comes back with its second.
    faults: list[str] = []
    lines = [_line(data, key) for key in LINE_KEYS]
    presenter_max, line_max = line_limits(site_config)
    for key, line in zip(LINE_KEYS, lines, strict=True):
        count = len(line.split())
        limit = presenter_max if key in _PRESENTER_LINES else line_max
        if count < _MIN_LINE_WORDS or count > limit:
            faults.append(f"{key} is {count} words; it must be {_MIN_LINE_WORDS} to {limit} words")
        elif line[-1] not in ".!?":
            faults.append(f"{key} must be one or more complete sentences")
    if not faults:
        min_words, _target, max_words = total_word_bounds(site_config)
        _script, reason = clean_script(" ".join(lines), corpus=corpus, min_words=min_words, max_words=max_words)
        if reason:
            faults.append(f"the six lines read together fail: {reason}")

    # Read from the reply, not the checked specs: a tag that is also too long has
    # no spec, and its name would wait for the next correction to be reported.
    people = data.get("people")
    if not isinstance(people, list) or not all(isinstance(p, str) for p in people):
        faults.append("people must list the full name of every person the story names, or be []")
    else:
        for keys in (("who_top", "who_main"), ("close_main",)):
            text = " | ".join(str(data.get(key) or "") for key in keys)
            person = person_on_tag(text, people, companies=str(data.get("kicker") or ""))
            if person:
                faults.append(
                    f"{' and '.join(keys)} must not name {person}: the text sits over the presenter's face and "
                    "reads as the presenter's own name; name the company or the role instead"
                )

    source = " ".join(str(data.get("source") or "").split())
    if not source or len(source) > 48:
        faults.append("source must name where the story is from, in 48 characters or fewer")
    elif not _source_named(source, corpus, url):
        faults.append(f"source {source!r} names an outlet the story's page does not; name only outlets it credits")
    source_line = f"Source: {source}"[:60]

    def spec(what: str, raw_spec: dict[str, Any]) -> dict[str, Any]:
        try:
            return sg.clean_spec(raw_spec)
        except sg.GraphicSpecError as exc:
            faults.append(f"{what}: {exc}")
            return {}

    number = spec("the number card", {
        "kind": "number", "kicker": data.get("kicker"), "figure": data.get("figure"),
        "label": data.get("figure_label"), "source": source_line,
    })
    who = spec("who", {
        "kind": "tag", "top": data.get("who_top"), "main": data.get("who_main"), "accent": data.get("who_accent"),
    })
    context = _context_spec(data)
    try:
        compare = sg.clean_spec(context)
    except sg.GraphicSpecError as exc:
        if context["kind"] == "statement":
            faults.append(f"context_main: {exc}")
        else:
            faults.append(f"the comparison: {exc}{_FACT_INSTEAD}")
        compare = {}
    catch = spec("the catch", {"kind": "catch", "bars": _bars_in_bytes(data.get("catch_bars")), "facts": data.get("catch_facts")})
    close = spec("the takeaway", {
        "kind": "tag", "top": "The takeaway", "main": data.get("close_main"),
        "accent": data.get("close_accent"), "foot": source_line,
    })
    labels_in = data.get("thing_labels")
    labels: list[str] = []
    if not isinstance(labels_in, list) or not 1 <= len(labels_in) <= _MAX_LABELS:
        faults.append(f"thing_labels must be a list of 1 to {_MAX_LABELS} short labels")
    else:
        labels = [spec("a thing_labels entry", {"kind": "label", "text": label}).get("text", "") for label in labels_in]
    thing_name = spec("thing_name", {"kind": "label", "text": data.get("thing_name"), "name": True}).get("text", "")
    if number and not number["kicker"]:
        faults.append("kicker must name the company or product the story is about")

    if number and who and compare and catch and close:
        known = source_numbers(corpus)
        shown = [number, who, compare, catch, labels, thing_name, close["main"]]
        unsourced = sorted({n for text in _strings(shown) for n in graphic_numbers(text)} - known)
        if unsourced:
            faults.append(
                f"these numbers on screen are not in the source at that size: {', '.join(unsourced[:6])}; "
                "show only numbers the source states"
            )
        for bar in [*compare.get("rows", []), *catch["bars"]]:
            in_bytes = {_plain(size) for size in _byte_sizes(bar["text"]).values()}
            if _plain(bar["value"]) not in graphic_numbers(bar["text"]) | in_bytes:
                faults.append(
                    f"the bar {bar['text']!r} has value {_plain(bar['value'])}, which is not a number in its "
                    "own text; a bar's value is the number its label shows"
                )

    picture = " ".join(str(data.get("thing_picture") or "").split())
    if not 12 <= len(picture) <= 300:
        faults.append("thing_picture must describe the object to draw in 12 to 300 characters")
    if faults:
        raise FormError("; ".join(faults[:6]))
    return Form(
        template="number", lines=lines, number=number, who=who, compare=compare, thing_name=thing_name,
        thing_labels=labels, thing_picture=picture, catch=catch, close=close, source=source,
    )


async def fill_form(
    *, pool: Any, site_config: Any, title: str, url: str, source_text: str, summary: str = "",
    subject: str = "", task_id: str | None = None,
) -> tuple[Form | None, str]:
    """Have the script model fill the form in. ``(form, note)``; ``form`` is ``None``
    when the story does not fit or the form still failed its checks after every correction (``note`` says which)."""
    from poindexter.services import news_shorts
    from poindexter.services.checked_llm_line import generate_checked_line
    from poindexter.services.prompt_manager import get_prompt_manager

    model = news_shorts._model(site_config)
    if not model:
        return None, "no news_shorts_script_model / video_director_model set"
    min_words, target_words, max_words = total_word_bounds(site_config)
    corpus = [title, summary, source_text]
    presenter_max, line_max = line_limits(site_config)
    kept: dict[str, Any] = {}

    def check(raw: str) -> tuple[str, str]:
        try:
            form = clean_form(raw, corpus=corpus, url=url, site_config=site_config)
        except FormError as exc:
            return "", str(exc)
        if form is None:
            kept["fits"] = False
            return "no-fit", ""
        kept["form"] = form
        return "ok", ""

    prompts = get_prompt_manager()
    _text, note = await generate_checked_line(
        pool=pool,
        model=model,
        prompt=prompts.get_prompt(
            "news_short.format_number", title=title, source=source_text,
            subject=subject or "technology news", target_words=target_words,
            min_words=min_words, max_words=max_words, presenter_words=presenter_max,
            line_words=line_max,
        ),
        check=check,
        fix_prompt=lambda reason: prompts.get_prompt("news_short.format_fix", reason=reason),
        phase="news_short_format",
        temperature=news_shorts._sc_float(site_config, "news_shorts_script_temperature", 0.5),
        max_tokens=max(600, _sc_int(site_config, "news_shorts_format_max_tokens")),
        timeout_s=float(max(30, _sc_int(site_config, "news_shorts_format_timeout_seconds"))),
        disable_thinking=news_shorts._sc_bool(site_config, "video_director_disable_thinking", True),
        label="news short format",
        task_id=task_id,
        max_fixes=max(0, _sc_int(site_config, "news_shorts_format_max_fixes")),
    )
    if kept.get("form") is not None:
        return kept["form"], note
    if kept.get("fits") is False:
        return None, "the story does not fit the format"
    return None, note or "the form was not filled in"


# ---------------------------------------------------------------------------
# The story's own picture
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StoryImage:
    path: str
    credit: str


def _lead_image_url(html_text: str, page_url: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text, "html.parser")
    for key, value in (("property", "og:image"), ("name", "twitter:image"), ("property", "og:image:url")):
        for tag in soup.find_all("meta"):
            if str(tag.get(key) or "").strip().lower() == value:
                content = str(tag.get("content") or "").strip()
                if content:
                    return urljoin(page_url, content)
    return ""


def image_credit(page_text: str, page_url: str) -> str:
    """Who the lead picture is credited to: the page's first image credit, else its site."""
    match = _IMAGE_CREDIT_RE.search(page_text or "")
    if match:
        return f"Image: {' '.join(match.group(1).split())}"[:50]
    host = (urlparse(page_url).hostname or "").removeprefix("www.")
    return f"Image: via {host}"[:50] if host else ""


async def fetch_story_image(
    *, site_config: Any, page_url: str, page_text: str, dest_dir: str, stem: str,
) -> StoryImage | None:
    """The story page's lead picture, saved beside the renders, or ``None``.

    The picture a publisher chose for its own story is the one image certain to
    be about it. Fetched through the scraper's guard like the page itself
    (``url_scraper._safe_get``), kept only when it is a real picture at least
    ``news_shorts_format_story_image_min_width`` wide, and shown with the
    credit the page gives it. Any miss is ``None`` and the Short draws its
    illustration instead.
    """
    import httpx

    from poindexter.services.url_scraper import URLScrapeError, _safe_get
    from poindexter.utils.exception_format import describe_exception

    if _sc(site_config, "news_shorts_format_story_image_enabled").strip().lower() not in ("true", "1", "yes", "on"):
        return None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0), follow_redirects=False) as client:
            page = await _safe_get(client, page_url, site_config)
            if page.status_code != 200:
                return None
            image_url = _lead_image_url(page.text, page_url)
            if not image_url:
                return None
            resp = await _safe_get(client, image_url, site_config)
        kind = str(resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(kind)
        if resp.status_code != 200 or not ext or not 0 < len(resp.content) <= _STORY_IMAGE_MAX_BYTES:
            return None
        os.makedirs(dest_dir, exist_ok=True)
        path = os.path.join(dest_dir, f"{stem}_story{ext}")
        with open(path, "wb") as fh:
            fh.write(resp.content)
        from PIL import Image

        with Image.open(path) as img:
            width, height = img.size
        if width < _sc_int(site_config, "news_shorts_format_story_image_min_width") or height < 200:
            os.remove(path)
            return None
    except (URLScrapeError, OSError, ValueError) as exc:
        logger.info("[news_short_format] no story picture for %s: %s", page_url[:80], describe_exception(exc))
        return None
    except Exception as exc:  # noqa: BLE001 — a picture is optional; the Short draws one instead
        logger.warning("[news_short_format] story picture fetch raised for %s: %s", page_url[:80], describe_exception(exc))
        return None
    return StoryImage(path=path, credit=image_credit(page_text, page_url))


# ---------------------------------------------------------------------------
# The shot list
# ---------------------------------------------------------------------------


def trigger_word(label: str, spoken: set[str]) -> str:
    """The word a label appears on: its first number or longer word that the line says.

    "350W TDP" is said "350 watts", so the number is the part to listen for;
    a label with no number waits for its first word of four letters or more.
    Empty when the line says none of them (the renderer then spaces the label).
    """
    candidates = re.findall(r"\d+", label) + [w.lower() for w in re.findall(r"[A-Za-z]{4,}", label)]
    return next((c for c in candidates if c in spoken), "")


def _label_overlays(form: Form, line: str, *, zone: str) -> list[dict[str, Any]]:
    """The thing's name at the top of the frame, then its labels in ``zone``.

    The name is an overlay and not part of the picture under it, because the
    picture moves: drawn on a photo card it slid off the top of the frame.
    """
    from poindexter.services.video_renderers.format_shots import words

    spoken = set(words(line))
    out: list[dict[str, Any]] = [
        {"kind": "label", "text": form.thing_name, "slot": 0, "zone": "top", "name": True},
    ]
    first_slot = 1 if zone == "top" else 0
    for n, label in enumerate(form.thing_labels):
        spec: dict[str, Any] = {"kind": "label", "text": label, "slot": first_slot + n, "zone": zone}
        key = trigger_word(label, spoken)
        if key:
            # Appears as the voice says it.
            spec["on"] = key
        out.append(spec)
    return out


def build_shot_list(
    form: Form, *, site_config: Any, niche_slug: str | None, model: str,
    image: StoryImage | None = None, now: datetime | None = None,
) -> dict[str, Any]:
    """The format's shot list, as a validated ``VideoShotList`` dump.

    Durations are the planned ones, from each line's word count; the renderer
    re-times them to the voice (``_align_shots_to_lines``). A niche with no
    presenter gets cards in the presenter's two slots.
    """
    from poindexter.schemas.video_shot_list import VideoShotList
    from poindexter.services import news_shorts
    from poindexter.services.media_subject_policy import resolve_media_policy, video_style_prefix

    policy = resolve_media_policy(site_config, niche_slug)
    wps = news_shorts._sc_float(site_config, "media_narration_words_per_second", 2.1)
    wps = wps if wps > 0 else 2.1
    picture_prompt = (
        f"{video_style_prefix(policy)}, {form.thing_picture}, one subject centered in a tall vertical frame, "
        "no text, no letters, no logos"
    )

    def presenter(tag: dict[str, Any], stand_in: dict[str, Any], intent: str) -> dict[str, Any]:
        if policy.presenter_available:
            return {"source": "presenter", "intent": intent, "overlays": [tag]}
        return {"source": "card", "intent": intent, "card": stand_in}

    who_stand_in = {
        "kind": "statement", "kicker": form.who["top"][:40], "line": form.who["main"], "accent": form.who["accent"],
    }
    close_stand_in = {
        "kind": "statement", "kicker": "The takeaway", "line": form.close["main"],
        "accent": form.close["accent"], "source": form.close["foot"],
    }
    if image is not None:
        thing = {
            "source": "card", "intent": f"the real {form.thing_name}",
            "card": {"kind": "photo", "credit": image.credit, "image_path": image.path},
            # What the slot is drawn from if the picture is gone by render time.
            "prompt": picture_prompt,
            "overlays": _label_overlays(form, form.lines[3], zone="lower"),
        }
    else:
        thing = {
            "source": "image_kenburns", "intent": f"what {form.thing_name} is", "prompt": picture_prompt,
            "overlays": _label_overlays(form, form.lines[3], zone="top"),
        }
    plan = [
        {"source": "card", "intent": "the figure that is the story", "card": form.number},
        presenter(form.who, who_stand_in, "who is involved"),
        {"source": "card", "intent": "what makes the figure mean something", "card": form.compare},
        thing,
        {"source": "card", "intent": "what is not settled", "card": form.catch},
        presenter(form.close, close_stand_in, "the takeaway"),
    ]
    shots: list[dict[str, Any]] = []
    offset = 0.0
    for idx, (shot, line) in enumerate(zip(plan, form.lines, strict=True)):
        duration = round(max(1.5, len(line.split()) / wps), 2)
        shots.append({**shot, "idx": idx, "line": line, "duration_s": duration, "narration_offset_s": round(offset, 2)})
        offset += duration
    shot_list = VideoShotList.model_validate(
        {
            "aspect": "9:16",
            "total_duration_s": round(offset, 2),
            "shots": shots,
            "director_model": f"{FORMAT_MODEL_PREFIX}{model}",
            "director_prompt_version": PROMPT_VERSION,
            "director_decided_at": (now or datetime.now(timezone.utc)).isoformat(),
        },
        context={"human_subjects": policy.human_subjects},
    )
    return shot_list.model_dump(mode="json")


def is_format_list(shot_list: Any) -> bool:
    """True for a shot list this module built (the director stages leave it alone)."""
    return isinstance(shot_list, dict) and str(shot_list.get("director_model") or "").startswith(FORMAT_MODEL_PREFIX)


@dataclass
class FormatResult:
    """What :func:`make` hands the graph: the script and its shot list, or why not."""

    script: str = ""
    shot_list: dict[str, Any] = field(default_factory=dict)
    form: dict[str, Any] = field(default_factory=dict)
    note: str = ""


async def make(
    *, pool: Any, site_config: Any, title: str, url: str, source_text: str, summary: str = "",
    subject: str = "", niche_slug: str | None = None, task_id: str | None = None, image_dir: str | None = None,
) -> FormatResult:
    """Fill the form and build its shot list. An empty ``script`` means "make it
    the old way", with ``note`` saying why."""
    from poindexter.services import news_shorts
    from poindexter.utils.exception_format import describe_exception

    form, note = await fill_form(
        pool=pool, site_config=site_config, title=title, url=url, source_text=source_text,
        summary=summary, subject=subject, task_id=task_id,
    )
    if form is None:
        return FormatResult(note=note)
    image = None
    if image_dir:
        image = await fetch_story_image(
            site_config=site_config, page_url=url, page_text=source_text,
            dest_dir=image_dir, stem=str(task_id or "draft"),
        )
    try:
        shot_list = build_shot_list(
            form, site_config=site_config, niche_slug=niche_slug,
            model=news_shorts._model(site_config), image=image,
        )
    except Exception as exc:  # noqa: BLE001 — a list that will not validate is "make it the old way"
        return FormatResult(note=f"the format's shot list did not validate: {describe_exception(exc)}")
    return FormatResult(script=form.script, shot_list=shot_list, form=form.as_metadata(), note=note)


__all__ = [
    "FORMAT_MODEL_PREFIX",
    "LINE_KEYS",
    "TEMPLATES",
    "Form",
    "FormError",
    "FormatResult",
    "StoryImage",
    "build_shot_list",
    "clean_form",
    "fetch_story_image",
    "fill_form",
    "graphic_numbers",
    "image_credit",
    "is_format_list",
    "make",
    "line_limits",
    "source_numbers",
    "template_for",
    "total_word_bounds",
    "trigger_word",
]
