"""
Tests for telegram_notifier.py (consolidate_alerts, format_consolidated_message).

send_alerts requires live Telegram credentials so is not tested here.
"""

from datetime import timedelta
from unittest.mock import patch

import pytest

# SPECIES_RARITY loads from CSV at import time; patch it to an empty dict so
# tests are hermetic (unknown species sort first, same as vagrant behaviour).
with patch("src.telegram_notifier.load_rarity_data", return_value={}):
    from src.telegram_notifier import consolidate_alerts, format_consolidated_message

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_OBS = lambda sub_id, loc, dt="2026-02-19 07:02", count=None, media=False, user="Alice": {  # noqa: E731
    "comName": "Straw-headed Bulbul",
    "sciName": "Pycnonotus zeylanicus",
    "speciesCode": "sthbul1",
    "locName": loc,
    "obsDt": dt,
    "howMany": count,
    "subId": sub_id,
    "hasRichMedia": media,
    "userDisplayName": user,
}


# ---------------------------------------------------------------------------
# consolidate_alerts
# ---------------------------------------------------------------------------


class TestConsolidateAlerts:
    def test_empty_input(self):
        assert consolidate_alerts([]) == []

    def test_single_alert_passthrough(self):
        alerts = [_OBS("S1", "Botanic Gardens")]
        result = consolidate_alerts(alerts)
        assert len(result) == 1
        assert result[0]["comName"] == "Straw-headed Bulbul"
        assert result[0]["locations"] == ["Botanic Gardens"]
        assert len(result[0]["observations"]) == 1

    def test_same_species_consolidated(self):
        alerts = [
            _OBS("S1", "Botanic Gardens"),
            _OBS("S2", "Kent Ridge Park"),
        ]
        result = consolidate_alerts(alerts)
        assert len(result) == 1
        assert set(result[0]["locations"]) == {"Botanic Gardens", "Kent Ridge Park"}
        assert len(result[0]["observations"]) == 2

    def test_duplicate_location_deduplicated(self):
        alerts = [
            _OBS("S1", "Botanic Gardens"),
            _OBS("S2", "Botanic Gardens"),
        ]
        result = consolidate_alerts(alerts)
        assert result[0]["locations"] == ["Botanic Gardens"]

    def test_different_species_not_merged(self):
        alerts = [
            _OBS("S1", "Botanic Gardens"),
            {
                **_OBS("S2", "Kent Ridge"),
                "comName": "Oriental Pied Hornbill",
                "speciesCode": "orphor1",
            },
        ]
        result = consolidate_alerts(alerts)
        assert len(result) == 2

    def test_rarity_sort_unknown_first(self):
        """Species absent from SPECIES_RARITY (freq=0) must sort before known ones."""
        with patch("src.telegram_notifier.SPECIES_RARITY", {"Common Myna": 0.8}):
            alerts = [
                {**_OBS("S1", "Loc A"), "comName": "Common Myna"},
                {**_OBS("S2", "Loc B"), "comName": "Straw-headed Bulbul"},
            ]
            result = consolidate_alerts(alerts)
        assert result[0]["comName"] == "Straw-headed Bulbul"  # unknown → 0
        assert result[1]["comName"] == "Common Myna"

    def test_observation_fields_preserved(self):
        alerts = [_OBS("S1", "Botanic Gardens", count=3, media=True, user="Bob")]
        obs = consolidate_alerts(alerts)[0]["observations"][0]
        assert obs["howMany"] == 3
        assert obs["hasRichMedia"] is True
        assert obs["userDisplayName"] == "Bob"
        assert obs["subId"] == "S1"


# ---------------------------------------------------------------------------
# format_consolidated_message
# ---------------------------------------------------------------------------


class TestFormatConsolidatedMessage:
    def _make_consolidated(
        self,
        sub_id="S1",
        loc="Botanic Gardens",
        dt="2026-02-19 07:02",
        count=None,
        media=False,
    ):
        alerts = [_OBS(sub_id, loc, dt=dt, count=count, media=media)]
        return consolidate_alerts(alerts)

    def test_empty_returns_empty_string(self):
        assert format_consolidated_message([]) == ""

    def test_contains_species_name(self):
        msg = format_consolidated_message(self._make_consolidated())
        assert "Straw-headed Bulbul" in msg

    def test_contains_location(self):
        msg = format_consolidated_message(self._make_consolidated())
        assert "Botanic Gardens" in msg

    def test_single_location_format(self):
        msg = format_consolidated_message(self._make_consolidated())
        assert "📍 Botanic Gardens" in msg

    def test_multiple_locations_format(self):
        alerts = [
            _OBS("S1", "Botanic Gardens"),
            _OBS("S2", "Kent Ridge Park"),
        ]
        msg = format_consolidated_message(consolidate_alerts(alerts))
        assert "📍 Locations:" in msg
        assert "Botanic Gardens" in msg
        assert "Kent Ridge Park" in msg

    def test_start_time_formatted(self):
        msg = format_consolidated_message(
            self._make_consolidated(dt="2026-02-19 07:02")
        )
        assert "Feb 19 | 07:02" in msg

    def test_end_time_shown_with_duration(self):
        consolidated = self._make_consolidated(sub_id="S1", dt="2026-02-19 07:02")
        durations = {"S1": "PT27M"}
        msg = format_consolidated_message(consolidated, durations)
        assert "07:02–07:29" in msg

    def test_end_time_crosses_hour(self):
        consolidated = self._make_consolidated(sub_id="S1", dt="2026-02-19 07:45")
        durations = {"S1": "PT30M"}
        msg = format_consolidated_message(consolidated, durations)
        assert "07:45–08:15" in msg

    def test_no_duration_shows_start_only(self):
        consolidated = self._make_consolidated(sub_id="S1", dt="2026-02-19 07:02")
        msg = format_consolidated_message(consolidated, durations=None)
        assert "Feb 19 | 07:02" in msg
        assert "–" not in msg

    def test_missing_sub_id_duration_skipped(self):
        consolidated = self._make_consolidated(sub_id="S1", dt="2026-02-19 07:02")
        # Duration dict doesn't contain S1
        msg = format_consolidated_message(consolidated, durations={"S99": "PT10M"})
        assert "Feb 19 | 07:02" in msg
        assert "–" not in msg

    def test_malformed_datetime_falls_back_to_raw(self):
        alerts = [_OBS("S1", "Botanic Gardens", dt="bad-datetime")]
        msg = format_consolidated_message(consolidate_alerts(alerts))
        assert "bad-datetime" in msg

    def test_count_shown(self):
        msg = format_consolidated_message(self._make_consolidated(count=5))
        assert "*Straw-headed Bulbul* (5)" in msg

    def test_count_one_not_shown(self):
        msg = format_consolidated_message(self._make_consolidated(count=1))
        assert "(1)" not in msg

    def test_no_count_when_none(self):
        msg = format_consolidated_message(self._make_consolidated(count=None))
        assert "(None)" not in msg
        assert "Straw-headed Bulbul*\n" in msg

    def test_count_range_across_observations(self):
        alerts = [
            _OBS("S1", "Botanic Gardens", count=2),
            _OBS("S2", "Kent Ridge Park", count=5),
        ]
        msg = format_consolidated_message(consolidate_alerts(alerts))
        assert "(2\u20135)" in msg

    def test_count_range_includes_one(self):
        alerts = [
            _OBS("S1", "Botanic Gardens", count=1),
            _OBS("S2", "Kent Ridge Park", count=4),
        ]
        msg = format_consolidated_message(consolidate_alerts(alerts))
        assert "(1\u20134)" in msg

    def test_media_icon_shown(self):
        msg = format_consolidated_message(self._make_consolidated(media=True))
        assert "📷" in msg

    def test_no_media_icon_when_false(self):
        msg = format_consolidated_message(self._make_consolidated(media=False))
        assert "📷" not in msg

    def test_checklist_link_present(self):
        msg = format_consolidated_message(self._make_consolidated(sub_id="S302079118"))
        assert "ebird.org/checklist/S302079118" in msg
