"""``docker_build/resumable_downloads.py``: a cancelled download continues in the next build.

2026-12-23: the deploy pass cancelled a worker image build four times in a row
while the 187 MB torch wheel was arriving at 0.1-0.16 MB/s. Poetry writes to a
temp file, so each build began the wheel at byte 0 and none could finish it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import threading
import zipfile
from functools import partial
from pathlib import Path

import pytest

SCRIPT = next(
    p for p in Path(__file__).resolve().parents if (p / "Dockerfile.worker").is_file()
) / "docker_build" / "resumable_downloads.py"
_spec = importlib.util.spec_from_file_location("resumable_downloads", SCRIPT)
assert _spec is not None and _spec.loader is not None
rd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rd)

BODY = bytes(range(256)) * 2048  # 512 KiB: several chunks
URL = "https://example.invalid/torch-2.14.0%2Bcpu-cp313.whl"
GOOD = {"sha256:" + hashlib.sha256(BODY).hexdigest()}


class CutOff(Exception):
    """The build was cancelled while bytes were arriving."""


class FakeServer:
    """A file server. ``cut_after`` cancels the transfer after that many bytes."""

    def __init__(self, body: bytes = BODY, *, ranges: bool = True):
        self.body, self.ranges = body, ranges
        self.cut_after: int | None = None
        self.requested: list[str | None] = []
        self.sent = 0

    def get(self, url, *, stream, headers, timeout):
        assert stream, "the whole file must not be read into memory"
        wanted = headers.get("Range")
        self.requested.append(wanted)
        start = int(wanted.removeprefix("bytes=").rstrip("-")) if wanted and self.ranges else 0
        if start and start >= len(self.body):
            return _Response(self, 416, b"")
        return _Response(self, 206 if start else 200, self.body[start:])


class _Response:
    def __init__(self, server: FakeServer, status_code: int, body: bytes):
        self.server, self.status_code, self.body = server, status_code, body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        assert self.status_code < 400, f"HTTP {self.status_code}"

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            if self.server.cut_after is not None and i >= self.server.cut_after:
                raise CutOff
            chunk = self.body[i:i + size]
            self.server.sent += len(chunk)
            yield chunk


verify = partial(rd.matches_a_hash, known=GOOD)


@pytest.fixture
def dest(tmp_path) -> Path:
    return tmp_path / "artifacts" / "ab" / "torch.whl"


def _cut_off_build(server: FakeServer, dest: Path) -> int:
    """One build cancelled part-way. Returns how many bytes it had received."""
    server.cut_after = len(BODY) // 2
    with pytest.raises(CutOff):
        rd.fetch(server.get, URL, dest, verify)
    server.cut_after = None
    return server.sent


def test_the_next_build_asks_only_for_the_rest(dest):
    server = FakeServer()
    got = _cut_off_build(server, dest)
    assert 0 < got < len(BODY)
    rd.fetch(server.get, URL, dest, verify)
    assert server.requested == [None, f"bytes={got}-"]
    assert server.sent == len(BODY), "every byte is downloaded exactly once"
    assert dest.read_bytes() == BODY


def _dropping(server: FakeServer, drops: int, after: int):
    """``server.get`` whose first ``drops`` responses end in a dropped connection."""
    left = [drops]

    def get(url, **kwargs):
        response = server.get(url, **kwargs)
        if not left[0]:
            return response
        left[0] -= 1
        whole = response.iter_content

        def cut(size):
            sent = 0
            for chunk in whole(size):
                if sent >= after:
                    raise ConnectionError("IncompleteRead")
                sent += len(chunk)
                yield chunk
            raise ConnectionError("IncompleteRead")

        response.iter_content = cut
        return response

    return get


def test_a_dropped_connection_is_reopened_in_the_same_build(dest):
    server = FakeServer()
    rd.fetch(_dropping(server, drops=2, after=1 << 16), URL, dest, verify)
    assert dest.read_bytes() == BODY
    assert len(server.requested) == 3
    assert server.requested[0] is None
    assert all(r and r.startswith("bytes=") for r in server.requested[1:])


def test_a_connection_that_brings_nothing_fails_the_build(dest):
    server = FakeServer()
    with pytest.raises(ConnectionError):
        rd.fetch(_dropping(server, drops=99, after=0), URL, dest, verify)
    assert len(server.requested) == 1, "no retry loop against a server that sends nothing"


def test_the_errors_requests_raises_are_the_ones_retried():
    requests = pytest.importorskip("requests")
    assert issubclass(requests.exceptions.ChunkedEncodingError, OSError)
    assert issubclass(requests.exceptions.ConnectionError, OSError)


def test_a_partial_file_is_never_seen_as_the_finished_one(dest):
    _cut_off_build(FakeServer(), dest)
    assert not dest.exists()
    # Poetry looks for a cached archive by these suffixes, in this directory.
    assert not [p for s in ("whl", "tar.gz", "tar.bz2", "bz2", "zip") for p in dest.parent.glob(f"*.{s}")]


def test_content_that_does_not_match_the_lock_is_discarded_not_resumed(dest):
    """Keeping it would fail every later build the same way."""
    changed = FakeServer(BODY[:-1] + b"\x00")
    with pytest.raises(RuntimeError, match="content check"):
        rd.fetch(changed.get, URL, dest, verify)
    assert not dest.exists()
    server = FakeServer()
    rd.fetch(server.get, URL, dest, verify)
    assert server.requested == [None], "the retry starts clean"
    assert dest.read_bytes() == BODY


def test_a_server_without_ranges_starts_over_instead_of_appending(dest):
    server = FakeServer(ranges=False)
    _cut_off_build(server, dest)
    rd.fetch(server.get, URL, dest, verify)
    assert dest.read_bytes() == BODY


def test_cancelled_after_the_last_byte_but_before_the_rename(dest):
    dest.parent.mkdir(parents=True)
    dest.with_name(dest.name + ".part").write_bytes(BODY)
    server = FakeServer()
    rd.fetch(server.get, URL, dest, verify)
    assert server.sent == 0
    assert dest.read_bytes() == BODY


def test_builds_side_by_side_download_a_file_once(dest):
    """The brain and worker images build in parallel on one shared cache mount."""
    server = FakeServer()
    builds = [threading.Thread(target=rd.fetch, args=(server.get, URL, dest, verify)) for _ in range(4)]
    for b in builds:
        b.start()
    for b in builds:
        b.join(timeout=30)
    assert server.requested == [None]
    assert dest.read_bytes() == BODY


def test_hash_check(tmp_path):
    f = tmp_path / "f"
    f.write_bytes(BODY)
    assert rd.matches_a_hash(f, GOOD)
    assert not rd.matches_a_hash(f, {"sha256:" + "0" * 64})
    assert rd.matches_a_hash(f, set()), "a package without hashes is left to Poetry to judge"


def test_zip_check(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("chrome", BODY)
    whole = buf.getvalue()
    f = tmp_path / "chrome.zip"
    for content, ok in ((whole, True), (whole[: len(whole) // 2], False),
                        (whole[:2000] + b"\xff\xff" + whole[2002:], False)):
        f.write_bytes(content)
        assert rd.is_intact_zip(f) is ok
