"""
Unit tests for services/web_research.py

Tests DuckDuckGo search, content extraction, and prompt formatting.

Rewritten 2026-05-29 (SiteConfig DI migration #272 leaf batch 2) after
``WebResearcher`` was converted from a module-level ``site_config``
singleton + ``set_site_config`` setter + ``_sc()``/``_web_research_int``
free helpers to constructor DI. ``WebResearcher`` now takes
``site_config`` in ``__init__``; tests construct it with a
``SiteConfig(initial_config={...})`` directly — zero shared module state.
"""

import asyncio
import socket
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.site_config import SiteConfig
from poindexter.services.web_research import WebResearcher

# getaddrinfo result that resolves any hostname to a public IP, so the
# url_scraper SSRF guard (run before every fetch + after every redirect)
# lets the request through. Shape matches socket.getaddrinfo's 5-tuples.
_PUBLIC_ADDRINFO = [
    (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443)),
]


class TestSearchSimple:
    async def test_returns_results(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("poindexter.services.web_research.WebResearcher._ddg_search") as mock:
            mock.return_value = [
                {"title": "Test", "url": "https://example.com", "snippet": "A test", "content": ""},
            ]
            results = await researcher.search_simple("test query", num_results=1)
            assert len(results) == 1
            assert results[0]["title"] == "Test"

    async def test_empty_on_failure(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("poindexter.services.web_research.WebResearcher._ddg_search") as mock:
            mock.return_value = []
            results = await researcher.search_simple("nonexistent", num_results=3)
            assert results == []


class TestDDGSearch:
    async def test_handles_import_error(self):
        """`ddgs` unavailable -> empty list, no network call.

        Production code imports `DDGS` from `ddgs`. Patch it to None so the
        import raises `ImportError` and the test can never accidentally hit
        the real DuckDuckGo network in an environment where `ddgs` is
        installed (closes #170).
        """
        researcher = WebResearcher(site_config=SiteConfig())
        with patch.dict(
            "sys.modules",
            {"ddgs": None},
        ):
            # Should fail gracefully — the import raises ImportError
            results = await researcher._ddg_search("test", 3)
            # _ddg_search catches ImportError and returns []
            assert isinstance(results, list)
            assert results == []


class TestExtractContent:
    async def test_extracts_from_html(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {}
            mock_response.text = """
            <html><body>
            <article>
                <h1>Test Article</h1>
                <p>This is the main content of the article with enough words to be useful.</p>
            </article>
            </body></html>
            """
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(return_value=mock_response)
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com/article")
            assert "main content" in content

    async def test_handles_404(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 404
            mock_response.headers = {}
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(return_value=mock_response)
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com/missing")
            assert content == ""

    async def test_empty_url_returns_empty(self):
        researcher = WebResearcher(site_config=SiteConfig())
        content = await researcher._extract_content("")
        assert content == ""


class TestExtractContentSSRF:
    """#1289 — DuckDuckGo result URLs are attacker-influenceable, so
    ``_extract_content`` routes every fetch through the shared url_scraper
    SSRF guard. Internal targets must be refused (degrade to "") instead of
    302-ing into the localhost admin plane. Literal-IP cases need no network:
    the denylist rejects before DNS, so if the guard regressed these tests
    would actually try to reach Prometheus / the metadata endpoint."""

    async def test_blocks_loopback_literal(self):
        researcher = WebResearcher(site_config=SiteConfig())
        content = await researcher._extract_content("http://127.0.0.1:9091/metrics")
        assert content == ""

    async def test_blocks_cloud_metadata_literal(self):
        researcher = WebResearcher(site_config=SiteConfig())
        content = await researcher._extract_content(
            "http://169.254.169.254/latest/meta-data/"
        )
        assert content == ""

    async def test_blocks_redirect_to_internal(self):
        """A public result page that 302s to localhost is refused at the hop."""
        researcher = WebResearcher(site_config=SiteConfig())
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"location": "http://127.0.0.1:9091/metrics"}
        mock_instance = AsyncMock()
        mock_instance.get = AsyncMock(return_value=redirect)
        mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_instance.__aexit__ = AsyncMock(return_value=False)
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient", return_value=mock_instance):
            content = await researcher._extract_content("https://attacker.example/post")
        assert content == ""


class TestExtractContentUserAgent:
    """``_extract_content`` identifies with the shared crawler UA via
    ``_safe_get``'s ``extra_headers`` — the on-the-wire seam, since
    ``_safe_get`` passes ``extra_headers`` straight to ``client.get``.
    Consolidation of the old hardcoded ``ContentResearcher/1.0`` spelling
    onto ``utils.crawler_ua.build_crawler_ua`` (contactless by default —
    the OSS leak guard — and ``+contact`` when ``crawler_contact_url`` is
    set). Mirrors the ``TestUserAgent`` pattern in
    ``test_check_published_links_job``.
    """

    _ARTICLE_HTML = (
        "<html><body><article><p>Some article content with enough "
        "words to extract.</p></article></body></html>"
    )

    def _fake_safe_get(self, captured: dict):
        async def _safe_get(client, url, site_config, *, extra_headers=None):
            captured["extra_headers"] = extra_headers
            resp = MagicMock()
            resp.status_code = 200
            resp.text = self._ARTICLE_HTML
            return resp

        return _safe_get

    @pytest.mark.asyncio
    async def test_sends_crawler_ua_contactless_by_default(self):
        researcher = WebResearcher(site_config=SiteConfig())
        captured: dict = {}
        with patch(
            "poindexter.services.web_research._safe_get",
            new=self._fake_safe_get(captured),
        ):
            await researcher._extract_content("https://example.com/article")

        ua = captured["extra_headers"]["User-Agent"]
        # No crawler_contact_url → contact-less form (OSS leak guard).
        assert ua == "Mozilla/5.0 (compatible; PoindexterContentResearcher/1.0)"

    @pytest.mark.asyncio
    async def test_user_agent_includes_contact_when_configured(self):
        researcher = WebResearcher(site_config=SiteConfig(initial_config={
            "crawler_contact_url": "https://gladlabs.io/bot",
        }))
        captured: dict = {}
        with patch(
            "poindexter.services.web_research._safe_get",
            new=self._fake_safe_get(captured),
        ):
            await researcher._extract_content("https://example.com/article")

        ua = captured["extra_headers"]["User-Agent"]
        assert ua == (
            "Mozilla/5.0 (compatible; PoindexterContentResearcher/1.0; "
            "+https://gladlabs.io/bot)"
        )


class TestFormatForPrompt:
    def test_formats_results(self):
        researcher = WebResearcher(site_config=SiteConfig())
        results = [
            {"title": "FastAPI Guide", "url": "https://fastapi.dev", "snippet": "Learn FastAPI", "content": "FastAPI is a modern framework."},
            {"title": "Django vs Flask", "url": "https://blog.dev", "snippet": "Comparison", "content": ""},
        ]
        formatted = researcher.format_for_prompt(results)
        assert "WEB RESEARCH" in formatted
        assert "FastAPI Guide" in formatted
        assert "https://fastapi.dev" in formatted
        assert "Learn FastAPI" in formatted

    def test_empty_results(self):
        researcher = WebResearcher(site_config=SiteConfig())
        assert researcher.format_for_prompt([]) == ""

    def test_respects_max_chars(self):
        researcher = WebResearcher(site_config=SiteConfig())
        results = [
            {"title": f"Article {i}", "url": f"https://example.com/{i}", "snippet": "x" * 200, "content": "y" * 500}
            for i in range(20)
        ]
        formatted = researcher.format_for_prompt(results, max_chars=500)
        assert len(formatted) < 800  # Some overhead but respects limit


class TestSearchFullPipeline:
    """Coverage for the main search() method which combines DDG + content fetch."""

    @pytest.mark.asyncio
    async def test_returns_enriched_results(self):
        researcher = WebResearcher(site_config=SiteConfig())

        async def fake_ddg(query, n):
            return [
                {"title": "A", "url": "https://a.example", "snippet": "snip a", "content": ""},
                {"title": "B", "url": "https://b.example", "snippet": "snip b", "content": ""},
            ]

        async def fake_extract(url, **_kwargs):
            return f"content from {url}"

        with patch.object(WebResearcher, "_ddg_search", side_effect=fake_ddg), \
             patch.object(WebResearcher, "_extract_content", side_effect=fake_extract):
            results = await researcher.search("query", num_results=2)

        assert len(results) == 2
        urls = {r["url"] for r in results}
        assert urls == {"https://a.example", "https://b.example"}
        for r in results:
            assert r["content"] == f"content from {r['url']}"

    @pytest.mark.asyncio
    async def test_empty_ddg_returns_empty(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch.object(WebResearcher, "_ddg_search", return_value=[]):
            results = await researcher.search("nothing", num_results=5)
        assert results == []

    @pytest.mark.asyncio
    async def test_extract_failures_filtered_out(self):
        """If one fetch raises, gather should not lose the others."""
        researcher = WebResearcher(site_config=SiteConfig())

        async def fake_ddg(query, n):
            return [
                {"title": "Good", "url": "https://good.example", "snippet": "ok", "content": ""},
                {"title": "Bad", "url": "https://bad.example", "snippet": "boom", "content": ""},
            ]

        async def fake_extract(url, **_kwargs):
            if "bad" in url:
                raise RuntimeError("fetch failed")
            return "good content"

        with patch.object(WebResearcher, "_ddg_search", side_effect=fake_ddg), \
             patch.object(WebResearcher, "_extract_content", side_effect=fake_extract):
            results = await researcher.search("q")

        # The failing fetch returns an Exception via return_exceptions=True;
        # the dict-or-not filter drops it. The good one stays.
        assert len(results) == 1
        assert results[0]["url"] == "https://good.example"
        assert results[0]["content"] == "good content"


class TestDDGTimeoutPath:
    @pytest.mark.asyncio
    async def test_ddg_timeout_returns_empty(self):
        """When asyncio.wait_for times out, _ddg_search must return []."""
        researcher = WebResearcher(site_config=SiteConfig())

        # Patch run_in_executor to return a future that never completes
        # by raising TimeoutError directly on the wait_for.
        async def _slow_wait_for(*args, **kwargs):
            raise asyncio.TimeoutError()

        # Make sure the import resolves so we don't hit the ImportError branch
        with patch.dict("sys.modules", {"ddgs": MagicMock(DDGS=MagicMock())}), \
             patch("asyncio.wait_for", new=_slow_wait_for):
            results = await researcher._ddg_search("test query", 5)
            assert results == []

    @pytest.mark.asyncio
    async def test_ddg_returns_results_on_success(self):
        """Verify _ddg_search transforms raw DDG output into the expected dict shape.

        Patch the `ddgs` module so the mocked `DDGS` wins and no real
        network call fires.
        """
        fake_ddgs = MagicMock()
        fake_ddgs_instance = MagicMock()
        fake_ddgs_instance.text.return_value = iter([
            {"title": "T1", "href": "https://t1.example", "body": "body 1"},
            {"title": "T2", "link": "https://t2.example", "snippet": "body 2"},
            {"title": "Skipped", "body": "no link, dropped"},  # no href/link → filtered
        ])
        fake_ddgs.return_value.__enter__ = MagicMock(return_value=fake_ddgs_instance)
        fake_ddgs.return_value.__exit__ = MagicMock(return_value=False)

        with patch.dict("sys.modules", {"ddgs": MagicMock(DDGS=fake_ddgs)}):
            researcher = WebResearcher(site_config=SiteConfig())
            results = await researcher._ddg_search("test", 3)

        assert len(results) == 2
        assert results[0]["url"] == "https://t1.example"
        assert results[0]["snippet"] == "body 1"
        assert results[1]["url"] == "https://t2.example"
        # Note: second result uses 'snippet' key not 'body', code checks both
        assert results[1]["snippet"] == "body 2"


class TestUnusableSearchLinks:
    """Brave cloaks its result links as relative ``/go/v1/<token>`` paths.

    On 2026-12-22 and 12-23 all five results for the day's article were such
    paths, nothing could be fetched, and the writer had no web sources.
    """

    CLOAKED = {"title": "C", "href": "/go/v1/ASo-3eWcowLkayvT4AGp6cZ0Yjv", "body": "b"}
    REAL = {"title": "R", "href": "https://real.example/a", "body": "b"}

    async def _search(self, answers, config=None):
        ddgs = MagicMock()
        ddgs.text.side_effect = answers
        cls = MagicMock()
        cls.return_value.__enter__ = MagicMock(return_value=ddgs)
        cls.return_value.__exit__ = MagicMock(return_value=False)
        cfg = {"web_research_ddg_retry_base_delay_ms": "0", **(config or {})}
        with patch.dict("sys.modules", {"ddgs": MagicMock(DDGS=cls)}):
            researcher = WebResearcher(site_config=SiteConfig(initial_config=cfg))
            return await researcher._ddg_search("test", 5), ddgs.text

    @pytest.mark.asyncio
    async def test_an_answer_of_only_cloaked_links_is_retried(self):
        results, text = await self._search([[self.CLOAKED] * 5, [self.REAL]])
        assert [r["url"] for r in results] == ["https://real.example/a"]
        assert text.call_count == 2

    @pytest.mark.asyncio
    async def test_cloaked_links_never_reach_the_caller(self):
        results, text = await self._search([[self.CLOAKED, self.REAL]])
        assert [r["url"] for r in results] == ["https://real.example/a"]
        assert text.call_count == 1

    @pytest.mark.asyncio
    async def test_nothing_usable_after_every_attempt_is_an_empty_result(self):
        results, text = await self._search([[self.CLOAKED]] * 3)
        assert results == []
        assert text.call_count == 3

    @pytest.mark.asyncio
    async def test_brave_is_not_asked_by_default(self):
        _, text = await self._search([[self.REAL]])
        asked = text.call_args.kwargs["backend"].split(",")
        assert "brave" not in asked and "auto" not in asked and "yahoo" in asked

    @pytest.mark.asyncio
    async def test_the_engine_list_is_a_setting(self):
        _, text = await self._search(
            [[self.REAL]], {"web_research_search_backends": "yahoo,startpage"}
        )
        assert text.call_args.kwargs["backend"] == "yahoo,startpage"

    def test_seeded_engine_list_matches_the_code_default(self):
        from poindexter.services.settings_defaults import DEFAULTS
        from poindexter.services.web_research import DEFAULT_SEARCH_BACKENDS

        assert DEFAULTS["web_research_search_backends"] == DEFAULT_SEARCH_BACKENDS


class TestExtractContentEdgeCases:
    @pytest.mark.asyncio
    async def test_no_article_or_main_or_body_returns_empty(self):
        """If the page has none of the expected containers, extract returns ''."""
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = "<html></html>"  # no body
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(return_value=mock_response)
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com/empty")
        assert content == ""

    @pytest.mark.asyncio
    async def test_strips_script_and_style(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = """
            <html><body>
                <script>var noise = 'should not appear';</script>
                <style>.x{color:red}</style>
                <article><p>Real content here.</p></article>
            </body></html>
            """
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(return_value=mock_response)
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com")

        assert "Real content here" in content
        assert "should not appear" not in content
        assert "color:red" not in content

    @pytest.mark.asyncio
    async def test_truncates_to_max_chars(self):
        from poindexter.services.web_research import MAX_CONTENT_CHARS
        researcher = WebResearcher(site_config=SiteConfig())
        long_text = "lorem ipsum " * 1000  # ~12000 chars
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = f"<html><body><article>{long_text}</article></body></html>"
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(return_value=mock_response)
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com")
        assert len(content) <= MAX_CONTENT_CHARS

    @pytest.mark.asyncio
    async def test_network_error_returns_empty(self):
        researcher = WebResearcher(site_config=SiteConfig())
        with patch("socket.getaddrinfo", return_value=_PUBLIC_ADDRINFO), \
                patch("httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.get = AsyncMock(side_effect=Exception("connection refused"))
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = mock_instance

            content = await researcher._extract_content("https://example.com")
        assert content == ""


class TestAppContainerWiring:
    """``AppContainer.web_research`` returns a memoised WebResearcher (#272 batch 2)."""

    def test_app_container_exposes_web_research(self):
        from poindexter.services.container import AppContainer

        container = AppContainer(site_config=SiteConfig(), pool=MagicMock())
        researcher = container.web_research
        assert isinstance(researcher, WebResearcher)

    def test_cached_property_memoises(self):
        from poindexter.services.container import AppContainer

        container = AppContainer(site_config=SiteConfig(), pool=MagicMock())
        assert container.web_research is container.web_research

    def test_reads_tunable_from_injected_site_config(self):
        sc = SiteConfig(initial_config={"web_research_max_concurrent": "7"})
        researcher = WebResearcher(site_config=sc)
        assert researcher._web_research_int("max_concurrent", 3) == 7


def _fake_ddgs_module(text_side_effect):
    """Build a ``MagicMock`` standing in for the ``ddgs`` module.

    ``text_side_effect`` is passed straight to the mocked ``DDGS().text``
    (a value to return, or a callable/list of side effects to raise/return).
    """
    instance = MagicMock()
    instance.text.side_effect = text_side_effect
    ddgs_cls = MagicMock()
    ddgs_cls.return_value.__enter__ = MagicMock(return_value=instance)
    ddgs_cls.return_value.__exit__ = MagicMock(return_value=False)
    return MagicMock(DDGS=ddgs_cls), instance


class TestDDGRetry:
    """DDG throttles under concurrent pipeline load (glad-labs-stack#877).

    A single transient failure used to zero out web-research grounding;
    ``_ddg_search`` now retries with bounded backoff + jitter before giving up.
    """

    @pytest.mark.asyncio
    async def test_transient_failure_is_retried_then_succeeds(self):
        calls = {"n": 0}

        def _flaky(query, max_results, backend):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("No results found.")
            return iter([{"title": "T", "href": "https://t.example", "body": "b"}])

        module, instance = _fake_ddgs_module(_flaky)
        researcher = WebResearcher(site_config=SiteConfig(initial_config={
            "web_research_ddg_retry_attempts": "3",
            "web_research_ddg_retry_base_delay_ms": "1",
        }))
        with patch.dict("sys.modules", {"ddgs": module}), \
             patch("asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            results = await researcher._ddg_search("q", 3)

        assert instance.text.call_count == 2  # failed once, retried, succeeded
        assert len(results) == 1
        assert results[0]["url"] == "https://t.example"
        sleep_mock.assert_awaited()  # backed off between attempts

    @pytest.mark.asyncio
    async def test_exhausts_retries_returns_empty(self):
        module, instance = _fake_ddgs_module(RuntimeError("Ratelimit"))
        researcher = WebResearcher(site_config=SiteConfig(initial_config={
            "web_research_ddg_retry_attempts": "2",
            "web_research_ddg_retry_base_delay_ms": "1",
        }))
        with patch.dict("sys.modules", {"ddgs": module}), \
             patch("asyncio.sleep", new_callable=AsyncMock):
            results = await researcher._ddg_search("q", 3)

        assert results == []
        assert instance.text.call_count == 2  # attempted twice, then gave up

    @pytest.mark.asyncio
    async def test_single_attempt_does_not_retry(self):
        module, instance = _fake_ddgs_module(RuntimeError("Ratelimit"))
        researcher = WebResearcher(site_config=SiteConfig(initial_config={
            "web_research_ddg_retry_attempts": "1",
        }))
        with patch.dict("sys.modules", {"ddgs": module}), \
             patch("asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            results = await researcher._ddg_search("q", 3)

        assert results == []
        assert instance.text.call_count == 1
        sleep_mock.assert_not_awaited()


# ---------------------------------------------------------------------------
# web_research_extract_failed — dedup key must separate distinct failures
# ---------------------------------------------------------------------------


class TestExtractFailedDedupKey:
    """The finding's dedup_key was the bare literal
    ``"web_research_extract_failed"``, so the dispatcher's fingerprint dedup
    collapsed EVERY extract failure — any query, any site, forever — into the
    first fire. A newly-broken source never paged again, which is why the
    2026-08-27 dead-GitHub-citation failure left no finding row at all.
    Keying by failing host keeps a known-bad site deduped while letting a new
    one through.
    """

    def test_hosts_extracted_from_failure_strings(self):
        from poindexter.services.web_research import _failure_hosts

        assert _failure_hosts(["https://a.example/x: boom"]) == {"a.example"}
        assert _failure_hosts(
            ["https://a.example/x: boom", "https://b.example/y: 404"]
        ) == {"a.example", "b.example"}

    def test_same_host_different_paths_collapse(self):
        from poindexter.services.web_research import _failure_hosts

        assert _failure_hosts(
            ["https://a.example/one: boom", "https://a.example/two: boom"]
        ) == {"a.example"}

    def test_unparseable_entry_still_separates(self):
        """A malformed entry must not fall back to a shared constant — an ugly
        key still distinguishes two different failures; a constant does not."""
        from poindexter.services.web_research import _failure_hosts

        hosts = _failure_hosts(["not a url at all", "also not a url"])
        assert len(hosts) == 2

    @pytest.mark.asyncio
    async def test_finding_dedup_key_includes_hosts(self):
        researcher = WebResearcher(site_config=SiteConfig())
        results = [
            {"title": "A", "url": "https://a.example/x", "snippet": "s"},
            {"title": "B", "url": "https://b.example/y", "snippet": "s"},
        ]
        # Mimic _extract_content's contract: record the failure, return "".
        # Patched with `new=` rather than an AsyncMock side_effect — the mock
        # retains the coroutine it awaited, which surfaces later in the run as
        # a spurious "coroutine ... was never awaited" RuntimeWarning against
        # an unrelated test.
        async def _fail(url, failures=None):
            if failures is not None:
                failures.append(f"{url}: boom")
            return ""

        with (
            patch.object(researcher, "_ddg_search", new_callable=AsyncMock, return_value=results),
            patch.object(researcher, "_extract_content", new=_fail),
            patch("poindexter.utils.findings.emit_finding") as emit,
        ):
            await researcher.search("q", num_results=2)

        emit.assert_called_once()
        key = emit.call_args.kwargs["dedup_key"]
        assert key != "web_research_extract_failed"
        assert "a.example" in key
        assert "b.example" in key


class TestLimitSettingsAreSeeded:
    """Every ``_web_research_int`` read has a DEFAULTS row carrying its code default.

    The key is built with an f-string, so ``settings_phantom_read_lint`` cannot see
    it. Until 2026-12-26 six of these were documented as tunable, yet no install had
    a row for them and ``poindexter settings set`` refused the key.
    """

    def test_every_read_is_seeded_with_the_same_default(self):
        import ast
        import inspect

        from poindexter.services import web_research
        from poindexter.services.settings_defaults import DEFAULTS

        reads = {}
        for node in ast.walk(ast.parse(inspect.getsource(web_research))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_web_research_int"
            ):
                key, default = node.args
                reads[f"web_research_{key.value}"] = (
                    default.value if isinstance(default, ast.Constant)
                    else getattr(web_research, default.id)
                )
        assert len(reads) >= 6
        assert reads == {k: int(DEFAULTS[k]) for k in reads}
