"""Exercise durable delivery through the cron and recovery entry points."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
import requests

from src import main
from src.delivery_store import delivery_database, run_lock
from src.fetch_alerts import store_alerts
from src.recover_deliveries import main as recover

WEBHOOK = "https://discord.com/api/webhooks/1234/discord-test-secret"
BOT_TOKEN = "telegram-test-secret"
TARGETS = {"telegram": "-1001", "discord": "1234"}


def sighting(sub_id="S1", code="sthbul1", *, species="Straw-headed Bulbul", location="Lake"):
    return {
        "subId": sub_id,
        "speciesCode": code,
        "comName": species,
        "locName": location,
        "obsDt": "2026-02-19 07:02",
        "howMany": 2,
        "userDisplayName": "Alice",
        "hasRichMedia": True,
    }


def response(status, data, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    return Mock(status_code=status, headers=headers, json=Mock(return_value=data))


def confirmed(transport, number):
    if transport == "discord":
        return response(200, {"id": str(number)})
    return response(200, {"ok": True, "result": {"message_id": number}})


def chunk_rows(db_path):
    with delivery_database(db_path) as db:
        return [
            dict(row)
            for row in db.execute("""
                SELECT j.batch_id, j.destination, c.position, c.attempts, c.error,
                       c.retry_at, c.message_id
                FROM delivery_jobs j JOIN delivery_chunks c ON j.id = c.job_id
                ORDER BY j.batch_id, j.destination, c.position
            """)
        ]


@pytest.fixture
def cron(tmp_path, monkeypatch):
    db_path = tmp_path / "data" / "alerts.db"
    monkeypatch.setenv("EBIRD_API_KEY", "ebird-test-secret")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", TARGETS["telegram"])
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", WEBHOOK)
    monkeypatch.delenv("DISCORD_TOGGER_EMOJI", raising=False)
    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    fetch = Mock(return_value=[sighting()])
    monkeypatch.setattr(main, "fetch_notable_sightings", fetch)
    durations = AsyncMock(return_value={"S1": None})
    monkeypatch.setattr("src.alert_processing.fetch_durations_async", durations)
    monkeypatch.setattr("src.alert_processing.fetch_checklists_async", AsyncMock(return_value={}))
    post = Mock(side_effect=AssertionError("Unexpected delivery request"))
    monkeypatch.setattr("src.delivery_http.requests.post", post)
    # Use a controllable clock for backoff without sleeps.
    now = Mock(return_value=1000)
    monkeypatch.setattr("src.delivery.time", Mock(time=now))
    return db_path, fetch, durations, post, now


def test_ingest_and_enqueue_roll_back_together(tmp_path):
    path = tmp_path / "alerts.db"
    assert store_alerts([], path, destinations=TARGETS) == []
    with delivery_database(path) as db:
        db.execute("""
            CREATE TRIGGER fail_enqueue BEFORE INSERT ON delivery_jobs
            WHEN NEW.destination = 'discord'
            BEGIN SELECT RAISE(ABORT, 'test failure'); END
        """)
    assert store_alerts([sighting()], path, destinations=TARGETS) is None
    with delivery_database(path) as db:
        for table in ("alerts", "delivery_batches", "delivery_observations", "delivery_jobs"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_upgrade_preserves_history_and_enqueues_new_sightings_once(tmp_path):
    path = tmp_path / "legacy.db"
    old, new = sighting(), sighting("S2")
    assert store_alerts([old], path) == [old]
    assert store_alerts([old, new, new], path, destinations=TARGETS) == [new]
    assert store_alerts([old, new], path, destinations=TARGETS) == []
    with delivery_database(path) as db:
        assert db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 2
        assert db.execute("SELECT subId FROM delivery_observations").fetchone()[0] == "S2"
        assert db.execute("SELECT COUNT(*) FROM delivery_jobs").fetchone()[0] == 2


@pytest.mark.parametrize("failed", ["discord", "telegram"])
def test_partial_failure_retries_only_failed_destination_during_ebird_outage(cron, failed, caplog):
    path, fetch, durations, post, now = cron
    post.side_effect = [
        requests.Timeout(BOT_TOKEN) if failed == "telegram" else confirmed("telegram", 1),
        requests.Timeout(WEBHOOK) if failed == "discord" else confirmed("discord", 2),
    ]
    assert main.run(path) == 1
    assert post.call_count == 2
    assert chunk_rows(path)[0 if failed == "discord" else 1]["retry_at"] == 1060

    fetch.return_value = None
    now.return_value = 1060
    post.reset_mock(side_effect=True)
    post.return_value = confirmed(failed, 3)
    assert main.run(path) == 1
    post.assert_called_once()
    url = post.call_args.args[0]
    assert (url == WEBHOOK) == (failed == "discord")
    assert all(row["message_id"] for row in chunk_rows(path))
    durations.assert_awaited_once_with(["S1"])
    assert BOT_TOKEN not in caplog.text and WEBHOOK not in caplog.text


@pytest.mark.parametrize(
    ("rate_limit_response", "retry_at"),
    [(response(429, {"retry_after": 12.5}), 1012.5), (response(429, {}, "15"), 1015)],
)
def test_multi_chunk_restart_honors_retry_after_and_keeps_confirmations(
    cron, rate_limit_response, retry_at
):
    path, fetch, durations, post, now = cron
    # All sightings fit Telegram, but each species consumes its own Discord chunk.
    first = sighting(species="First", location="A" * 1600)
    second = sighting(code="different", species="Second", location="B" * 1600)
    fetch.return_value = [first, second]
    post.side_effect = [
        confirmed("telegram", 1),
        confirmed("discord", 2),
        rate_limit_response,
    ]
    assert main.run(path) == 1
    failed_payload = post.call_args.kwargs
    assert failed_payload["params"] == {"wait": "true"}
    assert failed_payload["timeout"] == 10
    assert failed_payload["allow_redirects"] is False
    assert [row["message_id"] for row in chunk_rows(path)] == ["2", None, "1"]
    assert chunk_rows(path)[1]["retry_at"] == retry_at
    assert recover(["--db", str(path), "retry", "1", "discord"]) == 1
    with delivery_database(path) as db:
        prepared = json.loads(db.execute("SELECT prepared FROM delivery_batches").fetchone()[0])
        assert prepared["durations"] == {"S1": None}

    post.reset_mock(side_effect=True)
    post.return_value = confirmed("discord", 3)
    fetch.return_value = []
    now.return_value = 1012
    assert main.run(path) == 1
    post.assert_not_called()

    now.return_value = retry_at
    assert main.run(path) == 0
    post.assert_called_once_with(WEBHOOK, **failed_payload)
    assert [row["attempts"] for row in chunk_rows(path)] == [1, 2, 1]
    durations.assert_awaited_once_with(["S1"])


def test_parked_job_recovery_preserves_successful_destination(cron, capsys, caplog):
    path, fetch, _, post, _ = cron
    post.side_effect = [confirmed("telegram", 1), response(401, {"message": WEBHOOK})]
    assert main.run(path) == 1
    fetch.return_value = []
    post.reset_mock(side_effect=True)
    post.return_value = confirmed("discord", 2)
    assert main.run(path) == 1
    post.assert_not_called()

    assert recover(["--db", str(path), "list"]) == 0
    assert "1 discord parked HTTP 401" in capsys.readouterr().out
    assert recover(["--db", str(path), "retry", "1", "telegram"]) == 1
    assert recover(["--db", str(path), "retry", "1", "discord"]) == 0
    assert main.run(path) == 0
    post.assert_called_once()
    assert post.call_args.args == (WEBHOOK,)
    assert WEBHOOK not in caplog.text
    assert WEBHOOK.encode() not in path.read_bytes()
    assert BOT_TOKEN.encode() not in path.read_bytes()


@pytest.mark.parametrize("changed_url", ["", "https://discord.com/api/webhooks/999/other-token"])
def test_old_job_waits_for_its_original_destination(cron, monkeypatch, changed_url):
    path, fetch, _, post, now = cron
    post.side_effect = [confirmed("telegram", 1), response(500, {})]
    assert main.run(path) == 1
    fetch.return_value = []
    now.return_value = 6000
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", changed_url)
    post.reset_mock(side_effect=True)
    assert main.run(path) == 1
    post.assert_not_called()
    assert chunk_rows(path)[0]["message_id"] is None

    rotated_url = WEBHOOK.replace("discord-test-secret", "rotated-token")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", rotated_url)
    post.return_value = confirmed("discord", 2)
    assert main.run(path) == 0
    assert post.call_args.args == (rotated_url,)


@pytest.mark.parametrize(
    "settings",
    [
        {"TELEGRAM_CHAT_ID": ""},
        {"DISCORD_WEBHOOK_URL": "https://example.org/api/webhooks/1234/secret"},
        {"DISCORD_WEBHOOK_URL": "", "TELEGRAM_CHAT_ID": "", "TELEGRAM_BOT_TOKEN": ""},
    ],
)
def test_invalid_configuration_refuses_ingest(cron, monkeypatch, settings):
    path, fetch, _, post, _ = cron
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    assert main.run(path) == 1
    fetch.assert_not_called()
    post.assert_not_called()


@pytest.mark.parametrize("transport", ["telegram", "discord"])
def test_single_destination_on_fresh_install(cron, monkeypatch, transport):
    path, _, _, post, _ = cron
    custom_emoji = "<:togger:123456789012345678>"
    monkeypatch.setenv("DISCORD_TOGGER_EMOJI", custom_emoji)
    if transport == "discord":
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
        monkeypatch.delenv("TELEGRAM_CHAT_ID")
    else:
        monkeypatch.delenv("DISCORD_WEBHOOK_URL")
    post.side_effect = None
    post.return_value = confirmed(transport, 1)
    assert main.run(path) == 0
    post.assert_called_once()
    payload = post.call_args.kwargs["json"]
    if transport == "discord":
        assert payload["content"].endswith(f" · {custom_emoji}")
    else:
        assert payload["text"].endswith(" | 📷")
    assert [row["destination"] for row in chunk_rows(path)] == [transport]


def test_overlapping_cron_run_skips_fetch_and_delivery(cron):
    path, fetch, _, post, _ = cron
    path.parent.mkdir()
    with run_lock(path) as acquired:
        assert acquired
        assert main.run(path) == 0
        fetch.assert_not_called()
        post.assert_not_called()


def test_consolidated_comments_attach_to_matching_observations_in_discord(cron, monkeypatch):
    path, fetch, durations, post, _ = cron
    fetch.return_value = [
        {**sighting(), "obsId": "O1", "hasComments": False},
        {**sighting("S2"), "obsId": "O2", "hasComments": False},
        {**sighting(code="other", species="Other Bird"), "obsId": "O3"},
    ]
    checklists = AsyncMock(return_value={
        "S1": {
            "durationHrs": 1.617,
            "comments": "Whole-checklist note",
            "obs": [
                {"speciesCode": "sthbul1", "obsId": "wrong", "comments": "Wrong observation"},
                {"speciesCode": "sthbul1", "obsId": "O1", "comments": "First observation. " * 12},
                {"speciesCode": "other", "obsId": "O3"},
            ],
        },
        "S2": {
            "obs": [
                {"speciesCode": "sthbul1", "obsId": "O2", "comments": "Second observation"},
            ],
        },
    })
    monkeypatch.setattr("src.alert_processing.fetch_checklists_async", checklists)
    post.side_effect = [confirmed("telegram", 1), confirmed("discord", 2)]

    assert main.run(path) == 0
    checklists.assert_awaited_once_with(["S1", "S2"], "ebird-test-secret")
    durations.assert_not_awaited()
    telegram, discord = [call.kwargs["json"] for call in post.call_args_list]
    assert "First observation" not in telegram["text"]
    assert "Second observation" not in telegram["text"]
    assert "Whole-checklist note" not in discord["content"]
    assert "Wrong observation" not in discord["content"]
    lines = discord["content"].splitlines()
    first = lines.index("> *" + ("First observation. " * 12).strip() + "*")
    assert "07:02–08:39" in lines[first - 1]
    assert "S1)" in lines[first - 1]
    second = next(index for index, line in enumerate(lines) if "S2)" in line)
    assert lines[second + 1] == "> *Second observation*"
