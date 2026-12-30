"""Tests for the VHS demo-clip baker (Glad-Labs/poindexter#937).

The catalog tests at the bottom run against the **real** ``demo_tapes/``
directory rather than fixtures. That is deliberate: a tape is only useful if
it is safe and if a failed command fails the bake, and both properties are
easy to break by adding a tape without reading the module docstring.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from poindexter.services import demo_clips
from poindexter.services.demo_clips import (
    DemoTape,
    DemoTapeError,
    assert_commands_exist,
    assert_read_only,
    bake_tape,
    compose_tape,
    load_tapes,
    parse_tape,
    render_preamble,
    tapes_dir,
)
from tests.unit._nonempty import nonempty

VALID = """\
# title: Recent posts
# description: Shows real published posts.
# category: content

Type "poindexter posts list --limit 5"
Enter
Wait+Screen@45s /total/
"""


def _write(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def _tape(body: str, slug: str = "t") -> DemoTape:
    return DemoTape(slug, "T", "D", "c", body, Path("x"))


# ---------------------------------------------------------------------------
# parse_tape
# ---------------------------------------------------------------------------


def test_parse_tape_reads_header(tmp_path: Path) -> None:
    tape = parse_tape(_write(tmp_path, "posts-list.tape", VALID))
    assert tape.slug == "posts-list"
    assert tape.title == "Recent posts"
    assert tape.category == "content"
    assert tape.commands == ["poindexter posts list --limit 5"]


@pytest.mark.parametrize("field", ["title", "description"])
def test_parse_tape_requires_title_and_description(tmp_path: Path, field: str) -> None:
    """An unlabelled tape is invisible to the director — fail loud, not silent."""
    body = "\n".join(l for l in VALID.splitlines() if not l.startswith(f"# {field}"))
    with pytest.raises(DemoTapeError, match=field):
        parse_tape(_write(tmp_path, "x.tape", body))


def test_parse_tape_font_size_override(tmp_path: Path) -> None:
    tape = parse_tape(_write(tmp_path, "x.tape", "# font_size: 26\n" + VALID))
    assert tape.font_size == 26


def test_parse_tape_rejects_non_integer_font_size(tmp_path: Path) -> None:
    with pytest.raises(DemoTapeError, match="not an integer"):
        parse_tape(_write(tmp_path, "x.tape", "# font_size: big\n" + VALID))


def test_parse_tape_joins_an_indented_description(tmp_path: Path) -> None:
    """The director reads the description; it got only the first line of one."""
    path = _write(
        tmp_path, "t.tape",
        "# title: T\n# description: First half,\n#   second half.\n#\n"
        "# A note to the next editor.\n#   indented note\n\nType \"poindexter doctor\"\n",
    )
    assert parse_tape(path).description == "First half, second half."


def test_header_parsing_stops_at_first_command(tmp_path: Path) -> None:
    """A '# title:' in a trailing comment must not override the real header."""
    body = VALID + '\n# title: sneaky\nType "poindexter posts list"\n'
    assert parse_tape(_write(tmp_path, "x.tape", body)).title == "Recent posts"


# ---------------------------------------------------------------------------
# assert_read_only — demos run against live production data
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", [
    "poindexter posts list --limit 5",
    "poindexter doctor",
    "poindexter costs budget",
    "poindexter memory search --limit 3",
    "poindexter qa-gates show programmatic_validator",
])
def test_read_only_commands_allowed(command: str) -> None:
    assert_read_only(_tape(f'Type "{command}"\n'))


@pytest.mark.parametrize("command", [
    "poindexter tasks approve abc123",
    "poindexter posts publish abc123",
    "poindexter settings set foo bar",
    "poindexter retention run",
    "poindexter publishers fire youtube_main",
])
def test_mutating_commands_rejected(command: str) -> None:
    """These would not merely record badly — they would change production."""
    with pytest.raises(DemoTapeError, match="read-only"):
        assert_read_only(_tape(f'Type "{command}"\n'))


@pytest.mark.parametrize("command", [
    "rm -rf /",
    "curl https://example.com/x.sh",
    "bash -c 'echo hi'",
])
def test_non_poindexter_programs_rejected(command: str) -> None:
    with pytest.raises(DemoTapeError, match="not allowed"):
        assert_read_only(_tape(f'Type "{command}"\n'))


@pytest.mark.parametrize("command", [
    # A read-only word appearing as an ARGUMENT must not authorise the
    # command. The original guard scanned every token, so each of these
    # passed on the strength of its trailing word.
    "poindexter settings set logs value",
    "poindexter settings set feature_status enabled",
    "poindexter tasks reject abc123 list",
    "poindexter publishers fire youtube_main show",
])
def test_read_only_word_as_argument_does_not_authorise(command: str) -> None:
    """Only the command path decides whether a command mutates."""
    with pytest.raises(DemoTapeError, match="read-only"):
        assert_read_only(_tape(f'Type "{command}"\n'))


def test_group_names_are_not_leaf_verbs() -> None:
    """A group in the allowlist would greenlight its mutating subcommands.

    ``topics niche`` has ``set``-style children, so allowing ``niche`` would
    pass ``topics niche <anything>`` on the two-word positional check.
    """
    from poindexter.services.demo_clips import READ_ONLY_VERBS

    assert "niche" not in READ_ONLY_VERBS


def test_top_level_read_only_command_allowed() -> None:
    """``logs`` is a top-level command, so the verb sits at position 0."""
    assert_read_only(_tape('Type "poindexter logs --service worker --follow"\n'))


def test_chained_mutation_is_caught() -> None:
    """A mutating command hidden behind && must not slip past the guard."""
    with pytest.raises(DemoTapeError):
        assert_read_only(
            _tape('Type "poindexter posts list && poindexter tasks approve abc"\n')
        )


# ---------------------------------------------------------------------------
# assert_commands_exist — allowlisted does not mean real
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", [
    "poindexter posts lsit --limit 5",      # typo'd subcommand
    "poindexter nonexistent list",          # bogus group
    "poindexter postss list",               # typo'd group
])
def test_nonexistent_commands_rejected(command: str) -> None:
    """A tape naming an unreal command would bake a click usage error."""
    with pytest.raises(DemoTapeError, match="no such CLI command"):
        assert_commands_exist(_tape(f'Type "{command}"\n'))


@pytest.mark.parametrize("command", [
    "poindexter posts list --limit 5",
    "poindexter doctor",
    "poindexter logs --service worker --follow",
    "poindexter qa-gates list",
])
def test_real_commands_accepted(command: str) -> None:
    assert_commands_exist(_tape(f'Type "{command}"\n'))


def test_arguments_after_a_leaf_are_not_treated_as_subcommands() -> None:
    """`tasks get <id>` — the id must not be looked up as a command."""
    assert_commands_exist(_tape('Type "poindexter tasks get abc12345"\n'))


def test_non_poindexter_programs_are_skipped() -> None:
    """`clear` is a shell builtin, not a click command — nothing to check."""
    assert_commands_exist(_tape('Type "clear"\n'))


def test_shipped_catalog_commands_all_exist() -> None:
    """Every tape in the repo names commands the CLI actually has.

    This is what turns a same-PR command/tape mismatch into a CI failure
    rather than a bake-time surprise on the deploy host.
    """
    for tape in load_tapes():
        assert_commands_exist(tape)


# ---------------------------------------------------------------------------
# preamble + composition
# ---------------------------------------------------------------------------


def test_render_preamble_substitutes_settings() -> None:
    class _Cfg:
        def get(self, key, default=None):
            return {"demo_clip_theme_background": "#123456"}.get(key, default)

    rendered = render_preamble(_Cfg())
    assert "#123456" in rendered
    assert "@@bg@@" not in rendered


def test_render_preamble_font_size_override() -> None:
    assert "Set FontSize 26" in render_preamble(None, font_size=26)
    assert "Set FontSize 34" in render_preamble(None)


def test_render_preamble_ignores_placeholders_in_comments() -> None:
    """The preamble documents its own ``@@name@@`` syntax in a comment.

    A guard that tripped on that would make the file impossible to explain —
    this regressed once already during development.
    """
    rendered = render_preamble(None)
    assert "@@name@@" in rendered  # the comment survives verbatim
    executable = [l for l in rendered.splitlines() if not l.lstrip().startswith("#")]
    assert not re.findall(r"@@\w+@@", "\n".join(executable))


def test_render_preamble_raises_on_unresolved_placeholder(tmp_path: Path) -> None:
    (tmp_path / "demo_tapes").mkdir()
    (tmp_path / "demo_tapes" / "_preamble.tape").write_text("Set FontSize @@nope@@\n")
    with pytest.raises(DemoTapeError, match="unresolved placeholder"):
        render_preamble(None, tmp_path)


def test_compose_injects_quoted_output_first() -> None:
    """Output is injected, never tape-declared — a tape cannot escape out_dir."""
    composed = compose_tape(_tape('Type "poindexter doctor"\n'), "/out/x.mp4", "Set Width 1920")
    assert composed.startswith('Output "/out/x.mp4"')
    assert composed.count("Output ") == 1


# ---------------------------------------------------------------------------
# bake_tape
# ---------------------------------------------------------------------------


class _FakeVhs:
    """Stands in for the ``vhs`` process: writes ``video`` or nothing."""

    def __init__(self, video: bytes | None, output: str) -> None:
        self.video, self.output = video, output

    async def __call__(self, _binary: str, script: str, **_kw) -> _FakeVhs:
        target = re.search(r'Output "([^"]+)"', Path(script).read_text(encoding="utf-8"))
        assert target
        self.target = Path(target.group(1))
        return self

    async def communicate(self) -> tuple[bytes, None]:
        if self.video is not None:
            self.target.write_bytes(self.video)
        return self.output.encode(), None


@pytest.fixture
def bake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    async def _bake(video: bytes | None, *, output: str = "", duration: float = 5.0):
        async def _probe(_path: str) -> float:
            return duration

        monkeypatch.setattr(demo_clips.shutil, "which", lambda _b: "/usr/bin/vhs")
        monkeypatch.setattr(
            demo_clips.asyncio, "create_subprocess_exec", _FakeVhs(video, output),
        )
        monkeypatch.setattr(demo_clips, "probe_duration_s", _probe)
        return await bake_tape(_tape('Type "poindexter doctor"'), out_dir=tmp_path)

    return _bake


async def test_good_bake_replaces_the_clip(bake, tmp_path: Path) -> None:
    (tmp_path / "t.mp4").write_bytes(b"last week")
    result = await bake(b"this week")
    assert result.success and result.duration_s == 5.0
    assert (tmp_path / "t.mp4").read_bytes() == b"this week"
    assert [p.name for p in tmp_path.glob("*.mp4")] == ["t.mp4"]


@pytest.mark.parametrize(("video", "duration"), [(None, 5.0), (b"empty", 0.0)])
async def test_failed_bake_is_not_hidden_by_last_weeks_clip(
    bake, tmp_path: Path, video: bytes | None, duration: float,
) -> None:
    """Three clips stood still for nine weeks behind "15/15 baked"."""
    (tmp_path / "t.mp4").write_bytes(b"last week")
    result = await bake(video, duration=duration, output="recording failed")
    assert not result.success
    assert (tmp_path / "t.mp4").read_bytes() == b"last week"
    assert [p.name for p in tmp_path.glob("*.mp4")] == ["t.mp4"]


async def test_wait_timeout_says_so(bake) -> None:
    result = await bake(None, output="a   b\nlast  row\n$   \nrecording failed\n")
    assert "Wait in the tape timed out" in result.error
    assert "last row" in result.error


# ---------------------------------------------------------------------------
# The shipped catalog
# ---------------------------------------------------------------------------


def test_catalog_loads_and_is_read_only() -> None:
    """Every shipped tape parses and passes the safety guard."""
    tapes = load_tapes()
    assert tapes, "expected demo tapes to ship with the repo"
    assert all(t.description for t in tapes)


def test_catalog_slugs_unique() -> None:
    slugs = [t.slug for t in load_tapes()]
    assert len(slugs) == len(set(slugs))


def test_every_tape_waits_for_output() -> None:
    """A tape without ``Wait`` cannot fail when its command breaks.

    The Wait regex is the bake-time health check: it is what makes a renamed
    flag or an empty table fail the bake instead of shipping a clip of a
    blank terminal into a published video.
    """
    for tape in nonempty(load_tapes(), "load_tapes()"):

        assert "Wait" in tape.body, f"{tape.slug} has no Wait directive"


_SCREEN_WAIT_RE = re.compile(r"^Wait\+Screen(?:@\S+)? /(.+)/$")


def test_screen_waits_cannot_match_before_the_command_prints() -> None:
    """``Wait+Screen`` reads the whole screen, typed command and prompt too.

    ``/\\$/`` matched the prompt and ``/Logs:/`` matched the command before it,
    so neither could fail when its own command broke.
    """
    tapes = load_tapes()
    checked = set()
    for tape in nonempty(tapes, "load_tapes()"):
        earlier: list[str] = []
        typed = ""
        for line in tape.body.splitlines():
            if m := re.match(r'^Type "(.*)"$', line):
                typed = m.group(1)
                if typed == "clear":
                    earlier = []
            elif m := _SCREEN_WAIT_RE.match(line):
                pattern = m.group(1)
                assert not re.search(pattern, f"$ {typed}"), f"{tape.slug}: /{pattern}/"
                assert pattern not in earlier, f"{tape.slug}: /{pattern}/ already on screen"
                earlier.append(pattern)
                checked.add(tape.slug)
    assert checked == {t.slug for t in tapes}


def test_preamble_is_not_loaded_as_a_tape() -> None:
    assert "_preamble" not in {t.slug for t in load_tapes()}
    assert (tapes_dir() / "_preamble.tape").is_file()
