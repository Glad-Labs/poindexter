"""Show-format graphics: what a spec may hold and how it is laid out.

No browser here: ``clean_spec`` and ``build_graphic_html`` are pure. Drawing is
covered where it runs (the renderer tests stub ``render_graphics``).
"""

from __future__ import annotations

import re

import pytest

from poindexter.schemas.video_shot_list import CARD_KINDS, OVERLAY_KINDS
from poindexter.services import short_graphics as sg

STYLE = sg.style_from_settings(None)


def _number(**kw):
    return {"kind": "number", "kicker": "Intel · Crescent Island", "figure": "$22B",
            "label": "in AI chip commitments, reportedly", "source": "Source: Reuters", **kw}


def _compare(**kw):
    return {"kind": "compare", "kicker": "Who had this business", "rows": [
        {"name": "Nvidia", "value": 3_000_000, "text": "3M+ cards · $35B", "tag": "shipments suspended", "muted": True},
        {"name": "Intel", "value": 2_000_000, "text": "2M+ cards · up to $22B"},
    ], **kw}


def test_every_kind_the_schema_names_is_cleaned_and_drawn():
    specs = {
        "number": _number(),
        "compare": _compare(),
        "catch": {"kind": "catch", "bars": [{"label": "wanted", "value": 2e6, "text": "2,000,000+"}],
                  "facts": ["No firm orders yet"]},
        "photo": {"kind": "photo", "name": "Crescent Island", "credit": "Image: Intel", "image_path": "/x/p.jpg"},
        "statement": {"kind": "statement", "kicker": "The takeaway", "line": "Big number. Nothing signed.",
                      "accent": "Nothing signed."},
        "tag": {"kind": "tag", "top": "Alibaba · ByteDance · Tencent", "main": "want 2M+ chips", "accent": "2M+"},
        "label": {"kind": "label", "text": "350 W", "slot": 1},
    }
    assert set(specs) == set(CARD_KINDS + OVERLAY_KINDS)
    for kind, spec in specs.items():
        cleaned = sg.clean_spec(spec)
        doc = sg.build_graphic_html(
            cleaned, width=1080, height=1920, style=STYLE,
            image_uri="data:image/png;base64,AAAA" if kind == "photo" else None,
        )
        assert doc.startswith("<!DOCTYPE html>") and "window.__fit" in doc
        assert sg.is_overlay(cleaned) is (kind in OVERLAY_KINDS)


def test_a_figure_too_long_for_its_card_is_refused_not_cut():
    with pytest.raises(sg.GraphicSpecError, match="'figure' is 12 characters"):
        sg.clean_spec(_number(figure="$600 MILLION"))


def test_text_is_escaped_into_the_page():
    doc = sg.build_graphic_html(
        sg.clean_spec(_number(kicker="<script>x</script>", label='"a" & b')),
        width=1080, height=1920, style=STYLE,
    )
    assert "<script>x</script>" not in doc
    assert "&lt;script&gt;x&lt;/script&gt;" in doc and "&quot;a&quot; &amp; b" in doc


def test_bars_share_one_scale():
    assert sg.bar_widths([3_000_000, 2_000_000]) == [100.0, 66.67]
    doc = sg.build_graphic_html(sg.clean_spec(_compare()), width=1080, height=1920, style=STYLE)
    assert 'style="width:100.0%"' in doc and 'style="width:66.67%"' in doc


def test_a_bar_too_small_to_read_is_refused():
    spec = _compare()
    spec["rows"][1]["value"] = 10_000
    with pytest.raises(sg.GraphicSpecError, match="say this comparison in words"):
        sg.clean_spec(spec)


@pytest.mark.parametrize("value", [0, -5, "many", None, float("inf")])
def test_a_bar_needs_a_positive_number(value):
    spec = _compare()
    spec["rows"][0]["value"] = value
    with pytest.raises(sg.GraphicSpecError):
        sg.clean_spec(spec)


def test_a_compare_card_needs_two_rows_and_a_catch_card_needs_something():
    with pytest.raises(sg.GraphicSpecError, match="2 to 3 rows"):
        sg.clean_spec({"kind": "compare", "rows": [{"name": "A", "value": 1, "text": "1"}]})
    with pytest.raises(sg.GraphicSpecError, match="a bar or a fact"):
        sg.clean_spec({"kind": "catch"})


def test_an_accent_is_kept_only_where_the_headline_says_it():
    kept = sg.clean_spec({"kind": "tag", "main": "want 2M+ chips", "accent": "2M+"})
    dropped = sg.clean_spec({"kind": "tag", "main": "want 2M+ chips", "accent": "3M+"})
    assert kept["accent"] == "2M+" and dropped["accent"] == ""
    assert "<em>2M+</em>" in sg.build_graphic_html(kept, width=1080, height=1920, style=STYLE)


def test_unknown_keys_and_kinds():
    assert "evil" not in sg.clean_spec(_number(evil="x"))
    with pytest.raises(sg.GraphicSpecError, match="unknown graphic kind"):
        sg.clean_spec({"kind": "sparkle"})
    with pytest.raises(sg.GraphicSpecError, match="is an object"):
        sg.clean_spec("number")


def test_lower_labels_sit_above_the_caption_band():
    doc = sg.build_graphic_html(
        sg.clean_spec({"kind": "label", "text": "air-cooled", "slot": 2, "zone": "lower"}),
        width=1080, height=1920, style=STYLE,
    )
    top = float(doc.split('class="chip" style="top:')[1].split("%")[0])
    assert 50 < top < STYLE.safe_bottom_pct


@pytest.mark.parametrize("safe_bottom", ["60", "74", "90"])
def test_a_photos_credit_stays_above_the_labels_under_it(safe_bottom):
    """The credit is the photo box's last line; the first label used to cover it."""

    class _Cfg:
        def get(self, key, default=None):
            return safe_bottom if key == "short_graphics_safe_bottom_pct" else default

    style = sg.style_from_settings(_Cfg())
    photo = sg.build_graphic_html(
        sg.clean_spec({"kind": "photo", "credit": "Image: Intel", "image_path": "/x/p.jpg"}),
        width=1080, height=1920, style=style, image_uri="data:image/png;base64,AAAA",
    )
    box = re.search(r"\.photo\{[^}]*top:([\d.]+)%;height:([\d.]+)%", photo)
    label = sg.build_graphic_html(
        sg.clean_spec({"kind": "label", "text": "67 lines removed", "slot": 0, "zone": "lower"}),
        width=1080, height=1920, style=style,
    )
    first_label = float(label.split('class="chip" style="top:')[1].split("%")[0])
    assert float(box[1]) + float(box[2]) < first_label


def test_a_photo_card_is_not_drawn_without_its_picture():
    spec = sg.clean_spec({"kind": "photo", "image_url": "https://example.com/p.jpg"})
    with pytest.raises(sg.GraphicSpecError, match="without its image"):
        sg.build_graphic_html(spec, width=1080, height=1920, style=STYLE)


def test_a_bad_colour_setting_falls_back_to_the_default():
    class _Cfg:
        def get(self, key, default=None):
            return {"short_graphics_number_color": "red; }", "short_graphics_display_font": "Evil'); x"}.get(key, default)

    style = sg.style_from_settings(_Cfg())
    assert style.number == sg.DEFAULTS["short_graphics_number_color"]
    assert "'" not in style.display_font and ")" not in style.display_font
