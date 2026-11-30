import re
from html import unescape

import pytest

from src import discord_notifier, telegram_notifier
from src.alert_processing import consolidate_alerts

def sighting(sub_id="S1", *, species="Straw-headed Bulbul", location="Lake"):
    return {
        "subId": sub_id,
        "comName": species,
        "locName": location,
        "obsDt": "2026-02-19 07:02",
        "howMany": 2,
        "userDisplayName": "Alice",
        "hasRichMedia": True,
    }


def prepared(*alerts, durations=None):
    return {"species": consolidate_alerts(alerts), "durations": durations or {}}


def test_telegram_normal_output_is_unchanged():
    payload, = telegram_notifier.render_payloads(prepared(
        sighting(), sighting("S2", location="Park"), durations={"S1": "PT27M"},
    ))
    assert payload == {
        "text": (
            "🐦 *Straw-headed Bulbul* (2)\n📍 Locations: Lake, Park\n"
            "📅 Feb 19 | 07:02–07:29 | [Alice](https://ebird.org/checklist/S1) | 📷\n"
            "📅 Feb 19 | 07:02 | [Alice](https://ebird.org/checklist/S2) | 📷"
        ),
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }


def test_discord_escapes_display_text_and_disables_mentions_and_previews():
    obs = sighting(species="*Bird*", location="[#pond] @everyone\n<@123>")
    obs["userDisplayName"] = "Alice [Birder]"
    payload, = discord_notifier.render_payloads(prepared(obs))
    assert payload == {
        "content": (
            "🐦 **\\*Bird\\*** (2)\n📍 \\[\\#pond\\] @everyone \\<@123\\>\n"
            "Feb 19 · 07:02 · [Alice \\[Birder\\]](https://ebird.org/checklist/S1) · 📷"
        ),
        "allowed_mentions": {"parse": []},
        "flags": 4,
    }


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("<:togger:123456789012345678>", "<:togger:123456789012345678>"),
        ("<a:togger:123456789012345678>", "<a:togger:123456789012345678>"),
        ("", "📷"),
        (":togger:", "📷"),
    ],
)
def test_discord_uses_custom_emoji_only_for_observations_with_media(setting, expected):
    with_media = sighting()
    without_media = {**sighting("S2"), "hasRichMedia": False}
    payload, = discord_notifier.render_payloads(
        prepared(with_media, without_media), togger_emoji=setting
    )
    first, second = payload["content"].splitlines()[-2:]
    assert first.endswith(f"[Alice](https://ebird.org/checklist/S1) · {expected}")
    assert second.endswith("[Alice](https://ebird.org/checklist/S2)")


def test_discord_splits_between_observations_and_compacts_oversized_display_text():
    sightings = [
        sighting(f"S{i}", species="鳥📷", location=("🦆" * width) + str(i))
        for i, width in enumerate([650, 650, 2200, 650], start=1)
    ]
    payloads = discord_notifier.render_payloads(prepared(*sightings))
    messages = [payload["content"] for payload in payloads]
    assert len(messages) >= 3
    assert all(len(message.encode("utf-16-le")) // 2 <= 2000 for message in messages)
    assert all(message.startswith("🐦 **鳥📷**") for message in messages)
    assert "…" in "\n".join(messages)
    assert [
        f"checklist/{obs['subId']})"
        for message in messages
        for obs in sightings
        if f"checklist/{obs['subId']})" in message
    ] == [f"checklist/S{i})" for i in range(1, 5)]


def test_telegram_uses_safe_html_and_splits_large_species():
    sightings = [
        sighting(f"S{i}", species="*Bird*", location="A<&" * 720 + str(i))
        for i in range(3)
    ]
    payloads = telegram_notifier.render_payloads(prepared(*sightings))
    assert len(payloads) == 3
    for i, payload in enumerate(payloads):
        assert payload["parse_mode"] == "HTML"
        visible = unescape(re.sub(r"<[^>]+>", "", payload["text"]))
        assert len(visible.encode("utf-16-le")) // 2 <= 4096
        assert "<b>*Bird*</b>" in payload["text"]
        assert "&lt;&amp;" in payload["text"]
        assert f'<a href="https://ebird.org/checklist/S{i}">Alice</a>' in payload["text"]


def test_no_messages_for_empty_batch():
    assert telegram_notifier.render_payloads(prepared()) == []
    assert discord_notifier.render_payloads(prepared()) == []


def test_discord_keeps_entire_long_comment_with_observation_context():
    batch = prepared(sighting())
    source = "a*🐦" * 1000
    observation = batch["species"][0]["observations"][0]
    observation.update(comment=source, hasPhoto=False, speciesCode="sthbul1")
    emoji = "<:togger:123456789012345678>"
    messages = discord_notifier.render_delivery(batch, togger_emoji=emoji)
    assert len(messages) > 1
    comment_segments = []
    for payload, slots in messages:
        content = payload["content"]
        (index, slot), = slots
        assert (slot.sub_id, slot.species_code, slot.suffix) == ("S1", "sthbul1", f" · {emoji}")
        assert content.split("\n")[index].endswith("[Alice](https://ebird.org/checklist/S1)")
        assert len((content + slot.suffix).encode("utf-16-le")) // 2 <= 2000
        segment = content.split("\n> *", 1)[1]
        assert segment.endswith("*")
        assert not segment[:-1].endswith("\\")
        comment_segments.append(segment[:-1])
    assert "".join(comment_segments) == source.replace("*", r"\*")
