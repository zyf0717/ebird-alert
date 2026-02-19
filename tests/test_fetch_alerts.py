"""
Tests for fetch_alerts.py (store_alerts, fetch_notable_sightings).
"""

import os
import sqlite3
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from src.fetch_alerts import fetch_notable_sightings, store_alerts

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_SIGHTING = (
    lambda sub_id="S1", code="sthbul1", name="Straw-headed Bulbul": {  # noqa: E731
        "subId": sub_id,
        "speciesCode": code,
        "comName": name,
        "sciName": "Pycnonotus zeylanicus",
        "locId": "L123",
        "locName": "Botanic Gardens",
        "obsDt": "2026-02-19 07:02",
        "howMany": 1,
        "lat": 1.3138,
        "lng": 103.8159,
        "obsValid": 1,
        "obsReviewed": 0,
        "locationPrivate": 0,
        "subnational2Code": None,
        "subnational2Name": None,
        "subnational1Code": "SG-01",
        "subnational1Name": "Central Singapore",
        "countryCode": "SG",
        "countryName": "Singapore",
        "userDisplayName": "Alice",
        "obsId": "OBS1",
        "checklistId": "CL1",
        "presenceNoted": 0,
        "hasComments": 0,
        "firstName": "Alice",
        "lastName": "Smith",
        "hasRichMedia": 0,
    }
)


@pytest.fixture
def tmp_db(tmp_path):
    return str(tmp_path / "test_alerts.db")


# ---------------------------------------------------------------------------
# store_alerts
# ---------------------------------------------------------------------------


class TestStoreAlerts:
    def test_new_sighting_inserted_and_returned(self, tmp_db):
        result = store_alerts([_SIGHTING()], db_path=tmp_db)
        assert len(result) == 1
        assert result[0]["comName"] == "Straw-headed Bulbul"

    def test_duplicate_ignored(self, tmp_db):
        store_alerts([_SIGHTING()], db_path=tmp_db)
        result = store_alerts([_SIGHTING()], db_path=tmp_db)
        assert result == []

    def test_multiple_new_sightings(self, tmp_db):
        sightings = [
            _SIGHTING("S1", "sthbul1", "Straw-headed Bulbul"),
            _SIGHTING("S2", "orphor1", "Oriental Pied Hornbill"),
        ]
        result = store_alerts(sightings, db_path=tmp_db)
        assert len(result) == 2

    def test_primary_key_is_subid_plus_species(self, tmp_db):
        """Same subId but different speciesCode → both inserted."""
        sightings = [
            _SIGHTING("S1", "sthbul1", "Straw-headed Bulbul"),
            _SIGHTING("S1", "orphor1", "Oriental Pied Hornbill"),
        ]
        result = store_alerts(sightings, db_path=tmp_db)
        assert len(result) == 2

    def test_table_created_if_not_exists(self, tmp_db):
        store_alerts([], db_path=tmp_db)
        conn = sqlite3.connect(tmp_db)
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alerts'"
        ).fetchall()
        conn.close()
        assert len(tables) == 1

    def test_db_error_returns_none(self, tmp_db):
        with patch(
            "src.fetch_alerts.sqlite3.connect", side_effect=sqlite3.Error("fail")
        ):
            result = store_alerts([_SIGHTING()], db_path=tmp_db)
        assert result is None

    def test_empty_sightings_returns_empty_list(self, tmp_db):
        result = store_alerts([], db_path=tmp_db)
        assert result == []


# ---------------------------------------------------------------------------
# fetch_notable_sightings (mocked HTTP)
# ---------------------------------------------------------------------------


class TestFetchNotableSightings:
    def test_returns_json_on_success(self):
        mock_response = MagicMock()
        mock_response.json.return_value = [_SIGHTING()]
        mock_response.raise_for_status = MagicMock()

        with patch("src.fetch_alerts.requests.get", return_value=mock_response):
            result = fetch_notable_sightings(api_key="test-key")
        assert isinstance(result, list)
        assert result[0]["comName"] == "Straw-headed Bulbul"

    def test_returns_none_on_http_error(self):
        import requests as req

        with patch(
            "src.fetch_alerts.requests.get",
            side_effect=req.exceptions.RequestException("timeout"),
        ):
            result = fetch_notable_sightings(api_key="test-key")
        assert result is None

    def test_region_included_in_url(self):
        mock_response = MagicMock()
        mock_response.json.return_value = []
        mock_response.raise_for_status = MagicMock()

        with patch(
            "src.fetch_alerts.requests.get", return_value=mock_response
        ) as mock_get:
            fetch_notable_sightings(api_key="test-key", region="MY")
            called_url = mock_get.call_args[0][0]
        assert "/MY/" in called_url

    def test_api_key_sent_in_header(self):
        mock_response = MagicMock()
        mock_response.json.return_value = []
        mock_response.raise_for_status = MagicMock()

        with patch(
            "src.fetch_alerts.requests.get", return_value=mock_response
        ) as mock_get:
            fetch_notable_sightings(api_key="MY-SECRET-KEY")
            headers = mock_get.call_args[1]["headers"]
        assert headers["X-eBirdApiToken"] == "MY-SECRET-KEY"
