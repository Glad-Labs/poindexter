"""The news Short show format: the form's checks and the shot list built from it."""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from poindexter.schemas.video_shot_list import VideoShotList
from poindexter.services import media_subject_policy as msp
from poindexter.services import news_short_format as nsf

URL = "https://www.tomshardware.com/tech-industry/intel-crescent-island"
TITLE = "Intel reportedly lands up to $22 billion in Crescent Island AI GPU commitments"
SOURCE = (
    "(Image credit: Intel) Intel has reportedly landed up to $22 billion in commitments, Reuters reports. "
    "Alibaba, ByteDance, and Tencent are said to want over two million accelerators. "
    "Intel's GPU, codenamed Crescent Island, supports up to 480 GB of LPDDR5X memory and has a TDP of 350W, "
    "so it can be deployed in conventional air-cooled servers. "
    "Alibaba, ByteDance, and Tencent had previously ordered over three million of the Nvidia cards, worth "
    "more than $35 billion. However, Nvidia suspended shipments. "
    "Reuters' sources indicate that Chinese customers have not yet placed firm orders with Intel. "
    "Intel reportedly expects to commence volume production in the second quarter of 2027 and has told "
    "customers that it can supply more than 500,000 GPUs annually. "
    "Even this level of performance is above the threshold set by the U.S. government for AI accelerators "
    "exported to China without a license."
)
CORPUS = [TITLE, "", SOURCE]


def _form(**changes: Any) -> dict[str, Any]:
    form: dict[str, Any] = {
        "people": [],
        "kicker": "Intel · Crescent Island",
        "figure": "$22B",
        "figure_label": "in AI chip commitments, reportedly",
        "source": "Reuters, via Tom's Hardware",
        "line_1": "Intel has reportedly landed up to $22 billion in AI chip commitments.",
        "who_top": "Alibaba · ByteDance · Tencent",
        "who_main": "want 2M+ chips",
        "who_accent": "2M+",
        "line_2": "The buyers are Alibaba, ByteDance and Tencent.",
        "compare_kicker": "Who had this business",
        "compare_rows": [
            {"name": "Nvidia", "value": 3000000, "text": "3M+ cards · $35B", "tag": "shipments suspended"},
            {"name": "Intel", "value": 2000000, "text": "2M+ cards · up to $22B", "tag": "commitments"},
        ],
        "line_3": "Nvidia held that business, over 3 million cards worth $35 billion, until shipments stopped.",
        "thing_name": "Crescent Island",
        "thing_labels": ["350 W", "480 GB memory", "air-cooled"],
        "thing_picture": "a single large rectangular processor chip seated on a server circuit board",
        "line_4": "The chip is Crescent Island: 350 watts, 480 GB of memory, in air-cooled servers.",
        "catch_bars": [
            {"label": "wanted", "value": 2000000, "text": "2,000,000+"},
            {"label": "Intel can supply, per year", "value": 500000, "text": "500,000+"},
        ],
        "catch_facts": ["No firm orders yet", "Volume production: Q2 2027"],
        "line_5": "The catch: no firm orders yet, and Intel can supply about 500,000 a year.",
        "close_main": "Big number. Nothing signed.",
        "close_accent": "Nothing signed.",
        "line_6": "It is a big number with nothing signed.",
    }
    form.update(changes)
    return form


def _clean(**changes: Any):
    return nsf.clean_form(json.dumps(_form(**changes)), corpus=CORPUS, url=URL, site_config=None)


@pytest.fixture
def with_presenter(monkeypatch):
    base = msp.resolve_media_policy(None, None)
    policy = dataclasses.replace(base, human_subjects="allow", presenter_available=True)
    monkeypatch.setattr(msp, "resolve_media_policy", lambda *_a, **_kw: policy)
    return policy


class TestNoPersonOverThePresenter:
    @pytest.mark.parametrize("top", ["Kiryl Shutsemau, Meta engineer", "Shutsemau, Meta engineer", "KIRYL SHUTSEMAU"])
    def test_a_name_on_the_who_tag_is_refused(self, top):
        with pytest.raises(nsf.FormError, match="must not name Kiryl Shutsemau"):
            _clean(people=["Kiryl Shutsemau"], who_top=top)

    def test_a_name_in_the_tags_main_text_or_the_takeaway_is_refused(self):
        with pytest.raises(nsf.FormError, match="who_top and who_main must not name"):
            _clean(people=["Lip-Bu Tan"], who_main="Lip-Bu Tan wants 2M+", who_accent="2M+")
        with pytest.raises(nsf.FormError, match="close_main must not name"):
            _clean(people=["Lip-Bu Tan"], close_main="Tan has nothing signed.", close_accent="nothing signed.")

    def test_a_name_is_reported_with_the_length_fault_not_after_it(self):
        with pytest.raises(nsf.FormError, match="must not name Kiryl Shutsemau") as exc:
            _clean(people=["Kiryl Shutsemau"], who_main="Kiryl Shutsemau removed redundant code for faster memory", who_accent="")
        assert "a 'tag' holds 40" in str(exc.value)

    def test_a_role_passes_and_the_narration_may_say_the_name(self):
        form = _clean(people=["Kiryl Shutsemau"], who_top="A Meta engineer", line_2="Kiryl Shutsemau wrote the patch.")
        assert form.who["top"] == "A Meta engineer" and "Shutsemau" in form.lines[1]

    def test_a_surname_that_is_the_storys_company_is_the_company(self):
        assert nsf.person_on_tag("Dell · Nvidia", ["Michael Dell"], companies="Dell · PowerEdge") == ""
        assert nsf.person_on_tag("Michael Dell", ["Michael Dell"], companies="Dell · PowerEdge") == "Michael Dell"

    def test_part_of_a_word_is_not_a_name(self):
        assert nsf.person_on_tag("Standard chips", ["Lip-Bu Tan"]) == ""

    @pytest.mark.parametrize("people", [None, "Kiryl Shutsemau", [1]])
    def test_the_list_of_people_is_required(self, people):
        with pytest.raises(nsf.FormError, match="people must list"):
            _clean(people=people)


class TestNumbers:
    def test_the_source_supports_a_number_at_its_spoken_size(self):
        known = nsf.source_numbers(CORPUS)
        assert {"22", "22000000000", "2", "2000000", "3000000", "35000000000", "500000", "350", "480", "2027"} <= known

    def test_a_suffix_on_a_graphic_is_its_magnitude(self):
        assert nsf.graphic_numbers("3M+ cards · $35B") == {"3000000", "35000000000"}
        assert nsf.graphic_numbers("2,000,000+") == {"2000000"}
        assert nsf.graphic_numbers("Volume production: Q2 2027") == {"2027"}

    def test_a_unit_letter_is_not_a_magnitude(self):
        assert nsf.graphic_numbers("350 W") == {"350"}
        assert nsf.graphic_numbers("480 GB memory") == {"480"}
        assert nsf.graphic_numbers("700 MW · 1.5 TB/s") == {"700", "1.5"}

    @pytest.mark.parametrize("text", [
        "titans hold between $25 and $30 billion of compute",
        "from $25 to $30 billion",
        "$25-$30 billion",
        "$25–30B",
    ])
    def test_a_range_gives_its_magnitude_to_both_ends(self, text):
        assert {"25000000000", "30000000000"} <= nsf.source_numbers([text])
        assert nsf.graphic_numbers(text) == {"25000000000", "30000000000"}

    @pytest.mark.parametrize(("text", "wrong"), [
        ("cut from 8 to 2 million", "8000000"),
        ("grew from 900,000 to 2 million", "900000000000"),
        ("between 2024 and 2030 billion-dollar deals", "2024000000000"),
        ("it sold 3 and 5 million came later", "3000000"),
    ])
    def test_a_number_that_is_not_a_range_end_keeps_its_size(self, text, wrong):
        assert wrong not in nsf.source_numbers([text])


class TestForm:
    def test_a_form_from_the_story_passes(self):
        form = _clean()
        assert form is not None and form.template == "number"
        assert form.number["source"] == "Source: Reuters, via Tom's Hardware"
        assert form.script.startswith("Intel has reportedly landed") and len(form.lines) == 6
        assert [row["muted"] for row in form.compare["rows"]] == [False, False]
        assert form.close["foot"] == "Source: Reuters, via Tom's Hardware"

    def test_a_story_that_does_not_fit_is_none_not_an_error(self):
        assert nsf.clean_form('{"fits": false}', corpus=CORPUS, url=URL, site_config=None) is None

    def test_a_fenced_reply_still_parses(self):
        raw = "```json\n" + json.dumps(_form()) + "\n```"
        assert nsf.clean_form(raw, corpus=CORPUS, url=URL, site_config=None) is not None

    def test_a_reply_that_is_not_json(self):
        with pytest.raises(nsf.FormError, match="not a JSON object"):
            nsf.clean_form("Here is the form.", corpus=CORPUS, url=URL, site_config=None)

    def test_a_figure_at_the_wrong_magnitude_is_refused(self):
        with pytest.raises(nsf.FormError, match="not in the source at that size: 22000000"):
            _clean(figure="$22M")

    def test_a_number_the_story_never_states_is_refused_on_a_label(self):
        with pytest.raises(nsf.FormError, match="not in the source at that size: 900"):
            _clean(thing_labels=["900 W", "480 GB memory"])

    def test_a_bar_is_as_long_as_the_number_in_its_label(self):
        rows = _form()["compare_rows"]
        rows[1]["value"] = 2500000
        with pytest.raises(nsf.FormError, match="not a number in its own text"):
            _clean(compare_rows=rows)

    @pytest.mark.parametrize("values", [(480000, 9600), (480, 9600), (480, 9.6)])
    def test_byte_sizes_are_drawn_to_one_scale(self, values):
        """"480 KB" beside "9,600 bytes" was only accepted as 480 against 9,600, which drew the bars backwards."""
        source = [*CORPUS, "The model shrank from 480 KB to 9,600 bytes, or 9.6KB."]
        small = "9.6KB" if values[1] == 9.6 else "9,600 bytes"
        rows = [
            {"name": "Before", "value": values[0], "text": "480 KB", "tag": ""},
            {"name": "After", "value": values[1], "text": small, "tag": ""},
        ]
        form = nsf.clean_form(json.dumps(_form(compare_rows=rows)), corpus=source, url=URL, site_config=None)
        assert form is not None
        assert [row["value"] for row in form.compare["rows"]] == [480000, 9600]

    def test_a_byte_size_bar_with_another_value_is_refused(self):
        rows = [
            {"name": "Before", "value": 500, "text": "480 GB", "tag": ""},
            {"name": "After", "value": 350, "text": "350 GB", "tag": ""},
        ]
        with pytest.raises(nsf.FormError, match="'480 GB' has value 500, which is not a number in its own text"):
            _clean(compare_rows=rows)

    def test_a_presenter_line_longer_than_one_take_is_refused(self):
        with pytest.raises(nsf.FormError, match="line_2 is 12 words; it must be 4 to 9 words"):
            _clean(line_2="The buyers are Alibaba, ByteDance and Tencent, the three biggest Chinese clouds.")

    def test_a_number_in_the_narration_must_be_in_the_story(self):
        with pytest.raises(nsf.FormError, match="read together fail: these numbers are not in the source: 40"):
            _clean(line_6="It is 40 times bigger, with nothing signed.")

    def test_a_source_the_page_does_not_credit_is_refused(self):
        with pytest.raises(nsf.FormError, match="names an outlet the story's page does not"):
            _clean(source="Bloomberg")

    def test_text_too_long_for_its_graphic_names_the_field(self):
        with pytest.raises(nsf.FormError, match="'figure' is 12 characters"):
            _clean(figure="$22 BILLION!")

    def test_labels_are_one_to_three(self):
        with pytest.raises(nsf.FormError, match="1 to 3 short labels"):
            _clean(thing_labels=[])


class TestShotList:
    def test_with_a_presenter_the_format_is_six_shots_in_order(self, with_presenter):
        dump = nsf.build_shot_list(_clean(), site_config=None, niche_slug="glad-labs", model="anthropic/claude-x")
        shot_list = VideoShotList.model_validate(dump, context={"human_subjects": "allow"})
        assert [s.source for s in shot_list.shots] == [
            "card", "presenter", "card", "image_kenburns", "card", "presenter",
        ]
        assert [s.card["kind"] for s in shot_list.shots if s.card] == ["number", "compare", "catch"]
        assert shot_list.aspect == "9:16" and shot_list.timing == "fit"
        assert all(s.line for s in shot_list.shots)
        assert shot_list.shots[1].overlays[0]["main"] == "want 2M+ chips"
        assert shot_list.shots[5].overlays[0]["foot"] == "Source: Reuters, via Tom's Hardware"
        assert nsf.is_format_list(dump) and dump["director_prompt_version"] == "number-v3"
        assert round(sum(s.duration_s for s in shot_list.shots), 2) == shot_list.total_duration_s

    def test_labels_name_the_word_they_appear_on(self, with_presenter):
        dump = nsf.build_shot_list(_clean(), site_config=None, niche_slug=None, model="m")
        overlays = dump["shots"][3]["overlays"]
        assert [(o["text"], o.get("on"), o["slot"], o.get("name")) for o in overlays] == [
            ("Crescent Island", None, 0, True), ("350 W", "350", 1, None),
            ("480 GB memory", "480", 2, None), ("air-cooled", "cooled", 3, None),
        ]

    def test_the_storys_own_picture_takes_the_thing_slot(self, with_presenter):
        image = nsf.StoryImage(path="/video/t1_story.jpg", credit="Image: Intel")
        dump = nsf.build_shot_list(_clean(), site_config=None, niche_slug=None, model="m", image=image)
        thing = dump["shots"][3]
        assert thing["source"] == "card" and thing["card"]["kind"] == "photo"
        assert thing["card"]["image_path"] == "/video/t1_story.jpg" and thing["card"]["credit"] == "Image: Intel"
        # What is drawn if the picture is gone by render time.
        assert "processor chip" in thing["prompt"]
        # The name is an overlay at the top of the frame, not part of the
        # card: the card moves, and a name drawn on it slid out of the frame.
        assert "name" not in thing["card"]
        assert [(o["zone"], o["slot"], o.get("name")) for o in thing["overlays"]] == [
            ("top", 0, True), ("lower", 0, None), ("lower", 1, None), ("lower", 2, None),
        ]

    def test_without_a_presenter_cards_say_those_lines(self):
        dump = nsf.build_shot_list(_clean(), site_config=None, niche_slug=None, model="m")
        assert [s["source"] for s in dump["shots"]] == ["card", "card", "card", "image_kenburns", "card", "card"]
        assert dump["shots"][1]["card"] == {
            "kind": "statement", "kicker": "Alibaba · ByteDance · Tencent", "line": "want 2M+ chips", "accent": "2M+",
        }
        assert dump["shots"][5]["card"]["line"] == "Big number. Nothing signed."
        VideoShotList.model_validate(dump)

    def test_only_a_list_built_here_is_a_format_list(self):
        assert nsf.is_format_list({"director_model": "format:anthropic/claude-x"})
        assert not nsf.is_format_list({"director_model": "ollama/gemma"})
        assert not nsf.is_format_list(None)


class TestWhichFormat:
    class _Cfg:
        def __init__(self, value: str) -> None:
            self.value = value

        def get(self, key: str, default: Any = None) -> Any:
            return self.value if key == "news_shorts_format" else default

    def test_off_by_default(self):
        assert nsf.template_for(None) == ""
        assert nsf.DEFAULTS["news_shorts_format"] == ""

    def test_the_storys_choice_wins_over_the_setting(self):
        assert nsf.template_for(self._Cfg(""), "number") == "number"
        assert nsf.template_for(self._Cfg("number")) == "number"
        assert nsf.template_for(self._Cfg("number"), "Number ") == "number"

    def test_an_unknown_name_is_no_format(self):
        assert nsf.template_for(self._Cfg("sparkle")) == ""
        assert nsf.template_for(None, "sparkle") == ""


def test_the_picture_is_credited_as_the_page_credits_it():
    assert nsf.image_credit(SOURCE, URL) == "Image: Intel"
    assert nsf.image_credit("no credit line here", URL) == "Image: via tomshardware.com"


@pytest.mark.asyncio
async def test_a_form_that_fails_twice_means_make_it_the_old_way(monkeypatch):
    async def _unfilled(**_kw):
        return None, "rejected twice (line_2 is 12 words)"

    monkeypatch.setattr(nsf, "fill_form", _unfilled)
    made = await nsf.make(pool=None, site_config=None, title=TITLE, url=URL, source_text=SOURCE)
    assert made.script == "" and made.shot_list == {} and "rejected twice" in made.note


@pytest.mark.asyncio
async def test_a_filled_form_comes_back_as_script_and_shot_list(monkeypatch):
    form = _clean()

    async def _filled(**_kw):
        return form, ""

    monkeypatch.setattr(nsf, "fill_form", _filled)
    made = await nsf.make(pool=None, site_config=None, title=TITLE, url=URL, source_text=SOURCE)
    assert made.script == form.script and nsf.is_format_list(made.shot_list)
    assert made.form["template"] == "number"


def test_a_label_listens_for_its_number_first():
    spoken = {"draws", "350", "watts", "and", "petaflops", "1", "3", "memory"}
    assert nsf.trigger_word("350W TDP", spoken) == "350"
    assert nsf.trigger_word("Up to 480 GB memory", spoken) == "memory"
    assert nsf.trigger_word("liquid-cooled", spoken) == ""


def test_the_total_is_one_six_capped_lines_can_reach():
    minimum, target, maximum = nsf.total_word_bounds(None)
    presenter_max, line_max = nsf.line_limits(None)
    assert (presenter_max, line_max) == (9, 16)
    assert maximum == 2 * 9 + 4 * 16 and minimum <= target <= maximum


def test_the_lead_picture_is_the_pages_own_og_image():
    page = ('<html><head><meta name="twitter:image" content="/t.jpg">'
            '<meta property="og:image" content="https://cdn.example.com/lead.jpg"></head></html>')
    assert nsf._lead_image_url(page, "https://example.com/story") == "https://cdn.example.com/lead.jpg"
    assert nsf._lead_image_url('<meta name="twitter:image" content="/t.jpg">', "https://example.com/s") == "https://example.com/t.jpg"
    assert nsf._lead_image_url("<html></html>", "https://example.com/s") == ""


@pytest.mark.asyncio
async def test_the_story_picture_can_be_turned_off():
    class _Cfg:
        def get(self, key, default=None):
            return "false" if key == "news_shorts_format_story_image_enabled" else default

    assert await nsf.fetch_story_image(
        site_config=_Cfg(), page_url=URL, page_text=SOURCE, dest_dir="/nonexistent", stem="t",
    ) is None


class TestNothingToCompare:
    """A figure with no second number beside it still gets a Short in the format
    (2026-12-26: "cloned in 20 minutes" lost it over a one-bar chart)."""

    FACT = {"compare_rows": [], "context_main": "Nvidia suspended its shipments", "context_accent": "suspended"}

    def test_one_fact_takes_the_context_slot(self):
        form = _clean(**self.FACT)
        assert form.compare["kind"] == "statement"
        assert (form.compare["line"], form.compare["accent"]) == ("Nvidia suspended its shipments", "suspended")
        shots = nsf.build_shot_list(form, site_config=None, niche_slug=None, model="m")["shots"]
        assert shots[2]["source"] == "card" and shots[2]["card"]["kind"] == "statement"

    def test_a_single_bar_beside_a_fact_is_dropped(self):
        rows = [{"name": "Intel", "value": 2000000, "text": "2M+ cards"}]
        assert _clean(**{**self.FACT, "compare_rows": rows}).compare["kind"] == "statement"

    def test_two_bars_win_over_a_fact(self):
        assert _clean(context_main="Nvidia suspended its shipments").compare["kind"] == "compare"

    def test_neither_is_refused_and_says_what_to_do(self):
        with pytest.raises(nsf.FormError, match="put one fact in context_main"):
            _clean(compare_rows=[])

    def test_bars_that_cannot_be_drawn_point_to_the_fact(self):
        rows = [{"name": "Before", "value": 0, "text": "0 cards"}, {"name": "After", "value": 2000000, "text": "2M+"}]
        with pytest.raises(nsf.FormError, match="positive number.*put one fact in context_main"):
            _clean(compare_rows=rows)

    def test_a_fact_too_long_is_not_told_to_use_a_fact(self):
        with pytest.raises(nsf.FormError, match="context_main: 'line' is") as caught:
            _clean(**{**self.FACT, "context_main": "Nvidia suspended its shipments " * 3})
        assert "return an empty compare_rows" not in str(caught.value)

    def test_the_facts_numbers_are_checked_like_any_graphic(self):
        with pytest.raises(nsf.FormError, match="900"):
            _clean(**{**self.FACT, "context_main": "Nvidia lost 900 customers"})


@pytest.mark.asyncio
async def test_a_form_may_be_corrected_twice(monkeypatch):
    bad = json.dumps(_form(line_2="Too short."))
    replies = iter([bad, bad, json.dumps(_form())])
    calls: list[list[dict[str, str]]] = []

    async def _dispatch(_pool, messages, _model, **_kw):
        calls.append(messages)
        return type("C", (), {"text": next(replies)})()

    monkeypatch.setattr("poindexter.services.llm_providers.dispatcher.dispatch_complete", _dispatch)
    monkeypatch.setattr("poindexter.services.news_shorts._model", lambda _sc: "m")
    form, note = await nsf.fill_form(pool=None, site_config=None, title=TITLE, url=URL, source_text=SOURCE)
    assert form is not None and note == "retry" and len(calls) == 3
    # The model is shown the whole form it is asked to keep.
    assert calls[1][1]["content"] == bad


def test_every_fault_is_reported_at_once():
    """Corrections are few, so it has to be told everything (2026-12-22:
    a form sent back for one long field came back with another)."""
    with pytest.raises(nsf.FormError) as caught:
        _clean(
            figure="$22 BILLION!",
            line_2="The buyers are Alibaba, ByteDance and Tencent, the three biggest Chinese clouds.",
            source="Bloomberg",
        )
    message = str(caught.value)
    assert "line_2 is 12 words" in message
    assert "'figure' is 12 characters" in message
    assert "names an outlet the story's page does not" in message


def test_a_long_highlight_is_not_a_fault():
    form = _clean(close_main="Huge demand, not yet money in the bank", close_accent="not yet money in the bank")
    assert form is not None and form.close["accent"] == "not yet money in the bank"
