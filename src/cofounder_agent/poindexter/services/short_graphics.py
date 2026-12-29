"""Graphics for a show-format Short: full-frame cards and transparent overlays.

A news Short's strongest material is its numbers, and no image model can set
type: asked for "$22B" it draws something that looks like a number. So the
figures, names, bars and labels of a format Short are drawn by code, the way
``video_thumbnail`` and ``chart_render`` already draw theirs: plain HTML laid
out by the headless chromium the worker ships, then captured as a PNG.

Two kinds of graphic, named in ``schemas.video_shot_list``:

* **cards** (``CARD_KINDS``) fill the frame and are a shot of their own:
  ``number`` (the figure that is the story), ``compare`` (two or three
  quantities on one scale), ``catch`` (what is not settled), ``photo`` (the
  story's own picture, contained over a blurred copy of itself) and
  ``statement`` (one line said plainly, for a Short with no presenter to say
  it).
* **overlays** (``OVERLAY_KINDS``) are transparent and are laid over another
  shot in the final cut: ``tag`` (a name line and a headline over the
  presenter) and ``label`` (one spec over the picture of the thing).

``clean_spec`` is the only place a spec's shape is checked, and
``build_graphic_html`` is pure, so limits, escaping and bar widths test without
a browser. Only ``render_graphics`` needs chromium. It returns False for a
graphic it could not draw and never raises: the renderer's own ladder decides
what fills the slot.

Every colour and face is a ``short_graphics_*`` setting. Text sits above
``short_graphics_safe_bottom_pct`` of the frame's height, because the burned-in
captions and the Shorts player's own controls own the band below it.
"""

from __future__ import annotations

import base64
import html
import os
import re
from dataclasses import dataclass
from typing import Any

from poindexter.schemas.video_shot_list import CARD_KINDS, OVERLAY_KINDS
from poindexter.services.logger_config import get_logger
from poindexter.services.settings_defaults import DEFAULTS
from poindexter.utils.exception_format import describe_exception

logger = get_logger(__name__)

# Longest text each field may carry, in characters. A longer value is a form
# filled in wrong (a sentence where a label belongs), so it is refused, not cut:
# a clipped figure or name would be a different claim.
_LIMITS: dict[str, int] = {
    "kicker": 40, "figure": 10, "label": 70, "source": 60,
    "name": 40, "credit": 50, "row_name": 18, "row_text": 34, "row_tag": 34,
    "bar_label": 40, "bar_text": 20, "fact": 38,
    # ``accent`` is a part of the line it highlights, so it may be as long as one.
    "top": 48, "main": 40, "accent": 60, "foot": 60, "text": 22, "on": 24,
    "line": 60,
}
_MAX_ROWS = 3
_MAX_BARS = 2
_MAX_FACTS = 3
_LABEL_SLOTS = 4
# A bar under this share of the longest one is a sliver nobody can read, and
# the comparison it draws is then better said as a sentence.
_MIN_BAR_SHARE = 0.02

# Six hex digits exactly: the stylesheet appends two more for translucent fills.
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class GraphicSpecError(ValueError):
    """A card or overlay spec that cannot be drawn as given."""


@dataclass(frozen=True)
class GraphicStyle:
    ground: str
    ground_2: str
    accent: str
    number: str
    text: str
    dim: str
    display_font: str
    body_font: str
    safe_bottom_pct: float


@dataclass(frozen=True)
class GraphicJob:
    """One graphic to draw: a cleaned spec and where its PNG goes."""

    spec: dict[str, Any]
    output_path: str


def _setting(site_config: Any, key: str) -> str:
    default = DEFAULTS[key]
    if site_config is None:
        return default
    try:
        value = site_config.get(key, default)
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not stop a render
        return default
    return default if value in (None, "") else str(value)


def _color(site_config: Any, key: str) -> str:
    value = _setting(site_config, key).strip()
    return value if _COLOR_RE.fullmatch(value) else DEFAULTS[key]


def _font(site_config: Any, key: str) -> str:
    value = re.sub(r"[^A-Za-z0-9 _-]", "", _setting(site_config, key)).strip()
    return value or DEFAULTS[key]


def style_from_settings(site_config: Any) -> GraphicStyle:
    try:
        safe = float(_setting(site_config, "short_graphics_safe_bottom_pct"))
    except ValueError:
        safe = float(DEFAULTS["short_graphics_safe_bottom_pct"])
    return GraphicStyle(
        ground=_color(site_config, "short_graphics_ground_color"),
        ground_2=_color(site_config, "short_graphics_ground_color_2"),
        accent=_color(site_config, "short_graphics_accent_color"),
        number=_color(site_config, "short_graphics_number_color"),
        text=_color(site_config, "short_graphics_text_color"),
        dim=_color(site_config, "short_graphics_dim_color"),
        display_font=_font(site_config, "short_graphics_display_font"),
        body_font=_font(site_config, "short_graphics_body_font"),
        safe_bottom_pct=min(95.0, max(40.0, safe)),
    )


# ---------------------------------------------------------------------------
# Specs
# ---------------------------------------------------------------------------


def _text(spec: dict[str, Any], key: str, limit_key: str | None = None, *, required: bool = False) -> str:
    value = " ".join(str(spec.get(key) or "").split())
    limit = _LIMITS[limit_key or key]
    if required and not value:
        raise GraphicSpecError(f"{spec.get('kind')!r} needs a {key!r}")
    if len(value) > limit:
        raise GraphicSpecError(
            f"{key!r} is {len(value)} characters; a {spec.get('kind')!r} holds {limit}: {value[:60]!r}"
        )
    return value


def _positive(value: Any, what: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise GraphicSpecError(f"{what} must be a number, not {value!r}") from None
    if not number > 0 or number != number or number == float("inf"):
        raise GraphicSpecError(f"{what} must be a positive number, not {value!r}")
    return number


def _check_shares(values: list[float], what: str) -> None:
    if values and min(values) / max(values) < _MIN_BAR_SHARE:
        raise GraphicSpecError(
            f"{what}: the smallest bar would be under {_MIN_BAR_SHARE:.0%} of the largest; "
            "say this comparison in words"
        )


def is_overlay(spec: dict[str, Any]) -> bool:
    return str(spec.get("kind") or "") in OVERLAY_KINDS


def clean_spec(spec: Any) -> dict[str, Any]:
    """The spec with its text tidied, or ``GraphicSpecError`` naming what is wrong.

    Unknown keys are dropped, so a spec stored in a frozen shot list draws the
    same way whatever else the form that made it carried.
    """
    if not isinstance(spec, dict):
        raise GraphicSpecError(f"a graphic spec is an object, not {type(spec).__name__}")
    kind = str(spec.get("kind") or "")
    if kind == "number":
        return {
            "kind": kind,
            "kicker": _text(spec, "kicker"),
            "figure": _text(spec, "figure", required=True),
            "label": _text(spec, "label"),
            "source": _text(spec, "source"),
        }
    if kind == "compare":
        rows_in = spec.get("rows")
        if not isinstance(rows_in, list) or not 2 <= len(rows_in) <= _MAX_ROWS:
            raise GraphicSpecError(f"a compare card needs 2 to {_MAX_ROWS} rows")
        rows: list[dict[str, Any]] = []
        for row in rows_in:
            if not isinstance(row, dict):
                raise GraphicSpecError("each compare row is an object")
            rows.append({
                "name": _text({**row, "kind": kind}, "name", "row_name", required=True),
                "value": _positive(row.get("value"), "a compare row's value"),
                "text": _text({**row, "kind": kind}, "text", "row_text", required=True),
                "tag": _text({**row, "kind": kind}, "tag", "row_tag"),
                "muted": bool(row.get("muted")),
            })
        _check_shares([r["value"] for r in rows], "compare card")
        return {"kind": kind, "kicker": _text(spec, "kicker"), "rows": rows, "source": _text(spec, "source")}
    if kind == "catch":
        bars_in = spec.get("bars") or []
        facts_in = spec.get("facts") or []
        if not isinstance(bars_in, list) or not isinstance(facts_in, list):
            raise GraphicSpecError("a catch card's bars and facts are lists")
        if len(bars_in) > _MAX_BARS or len(facts_in) > _MAX_FACTS:
            raise GraphicSpecError(f"a catch card holds {_MAX_BARS} bars and {_MAX_FACTS} facts")
        bars: list[dict[str, Any]] = []
        for bar in bars_in:
            if not isinstance(bar, dict):
                raise GraphicSpecError("each catch bar is an object")
            bars.append({
                "label": _text({**bar, "kind": kind}, "label", "bar_label", required=True),
                "value": _positive(bar.get("value"), "a catch bar's value"),
                "text": _text({**bar, "kind": kind}, "text", "bar_text", required=True),
            })
        _check_shares([b["value"] for b in bars], "catch card")
        facts = [f for f in (_text({"kind": kind, "fact": f}, "fact") for f in facts_in) if f]
        if not bars and not facts:
            raise GraphicSpecError("a catch card needs a bar or a fact")
        return {"kind": kind, "kicker": _text(spec, "kicker") or "The catch", "bars": bars, "facts": facts}
    if kind == "photo":
        image = str(spec.get("image_path") or spec.get("image_url") or "").strip()
        if not image:
            raise GraphicSpecError("a photo card needs an image_path or image_url")
        return {
            "kind": kind,
            "name": _text(spec, "name"),
            "credit": _text(spec, "credit"),
            "image_path": str(spec.get("image_path") or "").strip(),
            "image_url": str(spec.get("image_url") or "").strip(),
        }
    if kind == "statement":
        line = _text(spec, "line", required=True)
        accent = _text(spec, "accent")
        return {
            "kind": kind,
            "kicker": _text(spec, "kicker"),
            "line": line,
            "accent": accent if accent and accent in line else "",
            "source": _text(spec, "source"),
        }
    if kind == "tag":
        main = _text(spec, "main", required=True)
        accent = _text(spec, "accent")
        return {
            "kind": kind,
            "top": _text(spec, "top"),
            "main": main,
            # Highlighted only where it is part of the headline as written.
            "accent": accent if accent and accent in main else "",
            "foot": _text(spec, "foot"),
            "on": _text(spec, "on"),
        }
    if kind == "label":
        try:
            slot = int(spec.get("slot") or 0)
        except (TypeError, ValueError):
            slot = 0
        return {
            "kind": kind,
            "text": _text(spec, "text", required=True),
            "slot": min(_LABEL_SLOTS - 1, max(0, slot)),
            "zone": "lower" if str(spec.get("zone") or "") == "lower" else "top",
            "name": bool(spec.get("name")),
            "on": _text(spec, "on"),
        }
    raise GraphicSpecError(f"unknown graphic kind {kind!r}; known: {CARD_KINDS + OVERLAY_KINDS}")


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _px(value: float) -> str:
    return f"{value:.1f}px"


def _data_uri(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}.get(ext)
    if not mime:
        return None
    try:
        with open(path, "rb") as fh:
            return f"data:image/{mime};base64,{base64.b64encode(fh.read()).decode('ascii')}"
    except OSError:
        return None


def bar_widths(values: list[float]) -> list[float]:
    """Each value as a percentage of the largest, one scale for the whole card."""
    top = max(values) if values else 0.0
    return [round(v / top * 100.0, 2) if top > 0 else 0.0 for v in values]


# Shrinks any element marked ``data-fit`` until it fits its parent's width. The
# chromium that draws the graphic measures it, so a figure of any length stays
# on one line and inside the frame.
_FIT_SCRIPT = """
window.__fit = function () {
  document.querySelectorAll('[data-fit]').forEach(function (el) {
    var size = parseFloat(getComputedStyle(el).fontSize), min = size * 0.35;
    var box = el.parentElement.clientWidth;
    while (size > min && el.scrollWidth > box) { size -= 2; el.style.fontSize = size + 'px'; }
  });
  return true;
};
"""


# A photo card's picture and credit sit between these: the box starts at
# ``_PHOTO_TOP_PCT`` and ends ``_PHOTO_LABEL_GAP_PCT`` above the first lower label.
_PHOTO_TOP_PCT = 22.0
_PHOTO_LABEL_GAP_PCT = 1.5


def _lower_labels_top_pct(style: GraphicStyle) -> float:
    """Where the first label under a contained photo starts, as % of the height."""
    return style.safe_bottom_pct - 17.0


def _base_css(width: int, height: int, style: GraphicStyle) -> str:
    u = width / 100.0
    # The credit is the box's last line, so a box that reaches into the label
    # band has its credit covered by the first label.
    photo_height = max(10.0, _lower_labels_top_pct(style) - _PHOTO_LABEL_GAP_PCT - _PHOTO_TOP_PCT)
    bottom = height * (100.0 - style.safe_bottom_pct) / 100.0
    display = f"'{style.display_font}','JetBrains Mono','Liberation Mono',monospace"
    body = f"'{style.body_font}','Liberation Sans',Arial,sans-serif"
    return f"""
html,body{{margin:0;width:{width}px;height:{height}px;overflow:hidden;background:transparent}}
body{{font-family:{body};color:{style.text};-webkit-font-smoothing:antialiased}}
*{{box-sizing:border-box}}
.card{{position:absolute;inset:0;background:
  repeating-linear-gradient(0deg,{style.accent}12 0 {_px(u * 0.3)},transparent {_px(u * 0.3)} {_px(u * 10)}),
  repeating-linear-gradient(90deg,{style.accent}12 0 {_px(u * 0.3)},transparent {_px(u * 0.3)} {_px(u * 10)}),
  radial-gradient(120% 70% at 50% 30%,{style.ground_2},{style.ground} 70%)}}
.pad{{position:absolute;left:{_px(u * 8)};right:{_px(u * 8)};top:{_px(u * 12)};bottom:{_px(bottom)};
  display:flex;flex-direction:column}}
.kicker{{font-family:{display};font-weight:800;font-size:{_px(u * 4.4)};letter-spacing:.08em;
  text-transform:uppercase;color:{style.accent};line-height:1.2}}
.kicker.warn{{color:{style.number}}}
.src{{font-family:{display};font-weight:500;font-size:{_px(u * 3.0)};color:{style.dim};
  margin-top:{_px(u * 1.6)};line-height:1.3}}
.mid{{margin:auto 0;min-width:0}}
.line{{min-width:0;overflow:hidden}}
.figure{{font-family:{display};font-weight:800;font-size:{_px(u * 34)};line-height:.95;
  color:{style.number};white-space:nowrap;letter-spacing:-.03em;display:inline-block}}
.label{{font-weight:700;font-size:{_px(u * 6.4)};line-height:1.18;margin-top:{_px(u * 4)}}}
.statement{{font-weight:700;font-size:{_px(u * 11)};line-height:1.08}}
.statement em{{font-style:normal;color:{style.number}}}
.rows{{display:flex;flex-direction:column;gap:{_px(u * 7.5)}}}
.who{{font-family:{display};font-weight:800;font-size:{_px(u * 5.6)};letter-spacing:.06em;
  text-transform:uppercase;line-height:1.1}}
.who.muted{{color:{style.dim}}}
.bar{{height:{_px(u * 6.2)};border-radius:{_px(u * 1.1)};background:{style.accent};
  margin:{_px(u * 2)} 0 {_px(u * 2)};min-width:{_px(u * 1.4)}}}
.bar.muted{{background:{style.dim}}}
.bar.warn{{background:{style.number}}}
.val{{font-weight:700;font-size:{_px(u * 6.2)};line-height:1.15;white-space:nowrap;display:inline-block}}
.tagline{{font-family:{display};font-weight:500;font-size:{_px(u * 3.2)};color:{style.dim};
  margin-top:{_px(u * 1)};line-height:1.3}}
.facts{{display:flex;flex-direction:column;gap:{_px(u * 3)};margin-top:{_px(u * 7)}}}
.facts span{{border-left:{_px(u * 0.9)} solid {style.accent};padding-left:{_px(u * 3)};
  font-weight:700;font-size:{_px(u * 6)};line-height:1.15}}
.blur{{position:absolute;inset:-6%;background-size:cover;background-position:center;
  filter:blur({_px(u * 4)}) brightness(.38) saturate(1.1)}}
.photo{{position:absolute;left:{_px(u * 6)};right:{_px(u * 6)};top:{_PHOTO_TOP_PCT:.1f}%;height:{photo_height:.1f}%;
  display:flex;flex-direction:column;justify-content:center;gap:{_px(u * 1.6)}}}
.photo img{{max-width:100%;max-height:100%;min-height:0;object-fit:contain;align-self:center;
  border-radius:{_px(u * 1.4)};box-shadow:0 {_px(u * 1.5)} {_px(u * 6)} #000a}}
.credit{{font-family:{display};font-weight:500;font-size:{_px(u * 2.8)};color:{style.dim};text-align:right}}
.tag{{position:absolute;left:{_px(u * 5)};right:{_px(u * 5)};top:7%;background:{style.ground}ee;
  border-left:{_px(u * 1.1)} solid {style.accent};border-radius:{_px(u * 1)};
  padding:{_px(u * 3)} {_px(u * 4)};display:flex;flex-direction:column;gap:{_px(u * 1.2)}}}
.tag .top{{font-family:{display};font-weight:500;font-size:{_px(u * 3.4)};color:{style.dim};line-height:1.25}}
.tag .main{{font-weight:700;font-size:{_px(u * 8.2)};line-height:1.08;white-space:nowrap;display:inline-block}}
.tag .main em{{font-style:normal;color:{style.number}}}
.tag .foot{{font-family:{display};font-weight:500;font-size:{_px(u * 2.8)};color:{style.dim};line-height:1.25}}
.chip{{position:absolute;left:{_px(u * 6)};max-width:{_px(u * 88)};background:{style.ground}ee;
  border-left:{_px(u * 1.1)} solid {style.number};border-radius:{_px(u * 0.8)};
  padding:{_px(u * 1.5)} {_px(u * 3.4)};font-weight:700;font-size:{_px(u * 7.4)};line-height:1.1;white-space:nowrap}}
.chip.name{{border-left-color:{style.accent};color:{style.accent};font-family:{display};font-weight:800;
  font-size:{_px(u * 4.4)};letter-spacing:.06em;text-transform:uppercase}}
"""


def _number_body(spec: dict[str, Any]) -> str:
    source = f'<div class="src">{_esc(spec["source"])}</div>' if spec["source"] else ""
    label = f'<div class="label">{_esc(spec["label"])}</div>' if spec["label"] else ""
    return (
        '<div class="card"></div><div class="pad">'
        f'<div class="kicker">{_esc(spec["kicker"])}</div>{source}'
        f'<div class="mid"><div class="line"><span class="figure" data-fit>{_esc(spec["figure"])}</span></div>{label}</div>'
        "</div>"
    )


def _compare_body(spec: dict[str, Any]) -> str:
    widths = bar_widths([r["value"] for r in spec["rows"]])
    rows: list[str] = []
    for row, width in zip(spec["rows"], widths, strict=True):
        muted = " muted" if row["muted"] else ""
        # Rows after the first take the second colour, so two bars read as two
        # things at a glance; a muted row keeps its grey.
        shade = muted or (" warn" if rows else "")
        tag = f'<div class="tagline">{_esc(row["tag"])}</div>' if row["tag"] else ""
        rows.append(
            f'<div class="row"><div class="who{muted}">{_esc(row["name"])}</div>'
            f'<div class="bar{shade}" style="width:{width}%"></div>'
            f'<div class="line"><span class="val" data-fit>{_esc(row["text"])}</span></div>{tag}</div>'
        )
    source = f'<div class="src">{_esc(spec["source"])}</div>' if spec["source"] else ""
    return (
        '<div class="card"></div><div class="pad">'
        f'<div class="kicker">{_esc(spec["kicker"])}</div>{source}'
        f'<div class="mid rows">{"".join(rows)}</div></div>'
    )


def _catch_body(spec: dict[str, Any]) -> str:
    widths = bar_widths([b["value"] for b in spec["bars"]])
    bars = []
    for i, (bar, width) in enumerate(zip(spec["bars"], widths, strict=True)):
        # The first bar is the claim, the rest are what it runs into.
        warn = " warn" if i else ""
        bars.append(
            f'<div class="row"><div class="tagline">{_esc(bar["label"])}</div>'
            f'<div class="bar{warn}" style="width:{width}%"></div>'
            f'<div class="line"><span class="val" data-fit>{_esc(bar["text"])}</span></div></div>'
        )
    facts = "".join(f"<span>{_esc(f)}</span>" for f in spec["facts"])
    facts_html = f'<div class="facts">{facts}</div>' if facts else ""
    return (
        '<div class="card"></div><div class="pad">'
        f'<div class="kicker warn">{_esc(spec["kicker"])}</div>'
        f'<div class="mid"><div class="rows" style="gap:5.5vw">{"".join(bars)}</div>{facts_html}</div></div>'
    )


def _photo_body(spec: dict[str, Any], image_uri: str) -> str:
    name = f'<div class="kicker">{_esc(spec["name"])}</div>' if spec["name"] else ""
    credit = f'<div class="credit">{_esc(spec["credit"])}</div>' if spec["credit"] else ""
    return (
        f'<div class="card"></div><div class="blur" style="background-image:url({image_uri})"></div>'
        f'<div class="pad">{name}</div>'
        f'<div class="photo"><img src="{image_uri}" alt="">{credit}</div>'
    )


def _statement_body(spec: dict[str, Any]) -> str:
    line = _esc(spec["line"])
    if spec["accent"]:
        accent = _esc(spec["accent"])
        line = line.replace(accent, f"<em>{accent}</em>", 1)
    kicker = f'<div class="kicker">{_esc(spec["kicker"])}</div>' if spec["kicker"] else ""
    source = f'<div class="src">{_esc(spec["source"])}</div>' if spec["source"] else ""
    return (
        f'<div class="card"></div><div class="pad">{kicker}{source}'
        f'<div class="mid statement">{line}</div></div>'
    )


def _tag_body(spec: dict[str, Any]) -> str:
    main = _esc(spec["main"])
    if spec["accent"]:
        accent = _esc(spec["accent"])
        main = main.replace(accent, f"<em>{accent}</em>", 1)
    top = f'<div class="top">{_esc(spec["top"])}</div>' if spec["top"] else ""
    foot = f'<div class="foot">{_esc(spec["foot"])}</div>' if spec["foot"] else ""
    return f'<div class="tag">{top}<div class="line"><span class="main" data-fit>{main}</span></div>{foot}</div>'


def _label_body(spec: dict[str, Any], style: GraphicStyle) -> str:
    # Top labels stack down from under the player's own header; lower ones sit
    # between a contained photo and the caption band.
    if spec["zone"] == "lower":
        top_pct = _lower_labels_top_pct(style) + spec["slot"] * 6.2
    else:
        top_pct = 8.0 + spec["slot"] * 6.6
    cls = "chip name" if spec["name"] else "chip"
    return f'<div class="{cls}" style="top:{top_pct:.1f}%">{_esc(spec["text"])}</div>'


def build_graphic_html(
    spec: dict[str, Any], *, width: int, height: int, style: GraphicStyle, image_uri: str | None = None,
) -> str:
    """The page that draws ``spec`` (already cleaned) at ``width`` x ``height``."""
    kind = spec["kind"]
    if kind == "number":
        body = _number_body(spec)
    elif kind == "compare":
        body = _compare_body(spec)
    elif kind == "catch":
        body = _catch_body(spec)
    elif kind == "photo":
        if not image_uri:
            raise GraphicSpecError("a photo card cannot be drawn without its image")
        body = _photo_body(spec, image_uri)
    elif kind == "statement":
        body = _statement_body(spec)
    elif kind == "tag":
        body = _tag_body(spec)
    elif kind == "label":
        body = _label_body(spec, style)
    else:  # pragma: no cover - clean_spec refuses unknown kinds first
        raise GraphicSpecError(f"unknown graphic kind {kind!r}")
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<style>{_base_css(width, height, style)}</style></head>"
        f"<body>{body}<script>{_FIT_SCRIPT}</script></body></html>"
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


async def render_graphics(
    jobs: list[GraphicJob], *, width: int, height: int, style: GraphicStyle, timeout_ms: int = 30000,
) -> list[bool]:
    """Draw every job in one browser. One bool per job, in order; never raises."""
    results = [False] * len(jobs)
    if not jobs:
        return results
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.warning("[short_graphics] playwright is not installed; %d graphic(s) not drawn", len(jobs))
        return results
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
            try:
                context = await browser.new_context(
                    viewport={"width": int(width), "height": int(height)}, device_scale_factor=1,
                )
                page = await context.new_page()
                for i, job in enumerate(jobs):
                    try:
                        spec = job.spec
                        uri = _data_uri(spec.get("image_path") or "") if spec["kind"] == "photo" else None
                        doc = build_graphic_html(spec, width=width, height=height, style=style, image_uri=uri)
                        await page.set_content(doc, wait_until="load", timeout=timeout_ms)
                        await page.evaluate("document.fonts.ready.then(function () { return window.__fit(); })")
                        await page.screenshot(
                            path=job.output_path, type="png", omit_background=is_overlay(spec),
                            clip={"x": 0, "y": 0, "width": int(width), "height": int(height)},
                        )
                        results[i] = os.path.exists(job.output_path)
                    except Exception as exc:  # noqa: BLE001 — one bad graphic must not lose the rest
                        logger.warning(
                            "[short_graphics] %s graphic not drawn: %s",
                            job.spec.get("kind"), describe_exception(exc),
                        )
            finally:
                try:
                    await browser.close()
                except Exception:  # noqa: BLE001  # silent-ok: best-effort close; the PNGs are already written
                    pass
    except Exception as exc:  # noqa: BLE001 — chromium failing to start is a fallback, not a crash
        logger.warning("[short_graphics] chromium failed: %s", describe_exception(exc))
    return results


__all__ = [
    "GraphicJob",
    "GraphicSpecError",
    "GraphicStyle",
    "bar_widths",
    "build_graphic_html",
    "clean_spec",
    "is_overlay",
    "render_graphics",
    "style_from_settings",
]
