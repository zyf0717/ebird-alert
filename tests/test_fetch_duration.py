"""
Tests for fetch_duration.py

Live network tests (real eBird URLs) are marked with @pytest.mark.network and
skipped by default. Run them with: pytest -m network
"""

import asyncio
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest

from src.fetch_duration import (
    _build_url,
    _extract_duration,
    fetch_duration,
    fetch_durations_async,
    parse_iso_duration,
)

# ---------------------------------------------------------------------------
# parse_iso_duration
# ---------------------------------------------------------------------------


class TestParseIsoDuration:
    def test_minutes_only(self):
        assert parse_iso_duration("PT27M") == timedelta(minutes=27)

    def test_hours_only(self):
        assert parse_iso_duration("PT1H") == timedelta(hours=1)

    def test_hours_and_minutes(self):
        assert parse_iso_duration("PT1H30M") == timedelta(hours=1, minutes=30)

    def test_seconds_only(self):
        assert parse_iso_duration("PT45S") == timedelta(seconds=45)

    def test_hours_minutes_seconds(self):
        assert parse_iso_duration("PT2H15M30S") == timedelta(
            hours=2, minutes=15, seconds=30
        )

    def test_zero_duration(self):
        assert parse_iso_duration("PT0M") == timedelta(0)

    def test_case_insensitive(self):
        assert parse_iso_duration("pt27m") == timedelta(minutes=27)

    def test_whitespace_stripped(self):
        assert parse_iso_duration("  PT18M  ") == timedelta(minutes=18)

    def test_invalid_returns_none(self):
        assert parse_iso_duration("27M") is None
        assert parse_iso_duration("invalid") is None
        assert parse_iso_duration("P27M") is None  # missing T

    def test_empty_string_returns_none(self):
        assert parse_iso_duration("") is None


# ---------------------------------------------------------------------------
# _build_url
# ---------------------------------------------------------------------------


class TestBuildUrl:
    def test_bare_id(self):
        assert _build_url("S302079118") == "https://ebird.org/checklist/S302079118"

    def test_full_url_passthrough(self):
        url = "https://ebird.org/checklist/S302079118"
        assert _build_url(url) == url

    def test_leading_slash_stripped(self):
        assert _build_url("/S302079118") == "https://ebird.org/checklist/S302079118"

    def test_whitespace_stripped(self):
        assert _build_url("  S302079118  ") == "https://ebird.org/checklist/S302079118"


# ---------------------------------------------------------------------------
# _extract_duration
# ---------------------------------------------------------------------------

_STRATEGY1_HTML = """
<span class="Badge Badge--plain Badge--icon" title="Duration: 27 minute(s)" style="color:inherit;">
  <svg class="Icon Icon--timer" aria-hidden="true"><use xlink:href="#Icon--timer"></use></svg>
  <span class="Badge-label">27 min</span>
</span>
"""

_STRATEGY1_FULL_HTML = f"""
<html><body>
  <time datetime="PT27M">
    {_STRATEGY1_HTML}
  </time>
</body></html>
"""

_STRATEGY2_HTML = """
<html><body>
  <time datetime="PT18M">
    <svg class="Icon Icon--timer" aria-hidden="true"><use xlink:href="#Icon--timer"></use></svg>
    <span class="Badge-label">18 min</span>
  </time>
</body></html>
"""

_STRATEGY3_HTML = """
<html><body>
  <time datetime="2026-02-19T07:02">Start time</time>
  <time datetime="PT50M">50 min</time>
</body></html>
"""

_NO_DURATION_HTML = """
<html><body>
  <time datetime="2026-02-19T07:02">Start time</time>
  <p>No duration here</p>
</body></html>
"""


class TestExtractDuration:
    def test_strategy1_title_attribute(self):
        assert _extract_duration(_STRATEGY1_FULL_HTML, "http://test") == "PT27M"

    def test_strategy2_svg_class(self):
        assert _extract_duration(_STRATEGY2_HTML, "http://test") == "PT18M"

    def test_strategy3_pt_datetime_fallback(self):
        assert _extract_duration(_STRATEGY3_HTML, "http://test") == "PT50M"

    def test_no_duration_returns_none(self):
        assert _extract_duration(_NO_DURATION_HTML, "http://test") is None

    def test_empty_html_returns_none(self):
        assert _extract_duration("", "http://test") is None


# ---------------------------------------------------------------------------
# fetch_duration (mocked HTTP)
# ---------------------------------------------------------------------------


class TestFetchDuration:
    def test_returns_iso_string_on_success(self):
        mock_response = MagicMock()
        mock_response.text = _STRATEGY1_FULL_HTML
        mock_response.raise_for_status = MagicMock()

        with patch("src.fetch_duration.requests.get", return_value=mock_response):
            result = fetch_duration("S302079118")
        assert result == "PT27M"

    def test_returns_none_on_http_error(self):
        import requests as req

        with patch(
            "src.fetch_duration.requests.get",
            side_effect=req.exceptions.RequestException("timeout"),
        ):
            result = fetch_duration("S302079118")
        assert result is None

    def test_returns_none_when_no_duration_in_page(self):
        mock_response = MagicMock()
        mock_response.text = _NO_DURATION_HTML
        mock_response.raise_for_status = MagicMock()

        with patch("src.fetch_duration.requests.get", return_value=mock_response):
            result = fetch_duration("S302079118")
        assert result is None

    def test_builds_url_from_bare_id(self):
        mock_response = MagicMock()
        mock_response.text = _STRATEGY1_FULL_HTML
        mock_response.raise_for_status = MagicMock()

        with patch(
            "src.fetch_duration.requests.get", return_value=mock_response
        ) as mock_get:
            fetch_duration("S302079118")
            called_url = mock_get.call_args[0][0]
        assert called_url == "https://ebird.org/checklist/S302079118"


# ---------------------------------------------------------------------------
# fetch_durations_async (mocked)
# ---------------------------------------------------------------------------


class TestFetchDurationsAsync:
    async def test_returns_dict_of_results(self):
        async def mock_fetch(checklist, timeout=10):
            return {"S302079118": "PT27M", "S302081037": "PT18M"}.get(checklist)

        with patch("src.fetch_duration.fetch_duration_async", side_effect=mock_fetch):
            result = await fetch_durations_async(["S302079118", "S302081037"])
        assert result == {"S302079118": "PT27M", "S302081037": "PT18M"}

    async def test_exception_in_one_does_not_break_others(self):
        async def mock_fetch(checklist, timeout=10):
            if checklist == "SBAD":
                raise RuntimeError("network failure")
            return "PT27M"

        with patch("src.fetch_duration.fetch_duration_async", side_effect=mock_fetch):
            result = await fetch_durations_async(["S302079118", "SBAD"])
        assert result["S302079118"] == "PT27M"
        assert result["SBAD"] is None

    async def test_empty_list_returns_empty_dict(self):
        result = await fetch_durations_async([])
        assert result == {}


# ---------------------------------------------------------------------------
# Live network tests (skipped by default)
# ---------------------------------------------------------------------------


@pytest.mark.network
class TestFetchDurationLive:
    @pytest.mark.parametrize(
        "checklist, expected",
        [
            ("https://ebird.org/checklist/S302079118", "PT27M"),
            ("S302079118", "PT27M"),
        ],
    )
    def test_sync(self, checklist, expected):
        assert fetch_duration(checklist) == expected

    async def test_async_concurrent(self):
        cases = {
            "S302079118": "PT27M",
            "S302081037": "PT18M",
            "S302084952": "PT50M",
        }
        results = await fetch_durations_async(list(cases))
        for sub_id, expected in cases.items():
            assert results[sub_id] == expected, f"{sub_id}: got {results[sub_id]!r}"
