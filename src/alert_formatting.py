"""Render sighting batches into independently valid message chunks."""

import re
from datetime import datetime
from html import escape
from typing import NamedTuple

from .fetch_duration import CHECKLIST_BASE_URL, CHECKLIST_ID, parse_iso_duration

CAMERA_EMOJI = "📷"

_DISCORD_MARKDOWN = re.compile(r"([\\`*_~|\[\]()<>#!])")
_TELEGRAM_MARKDOWN = re.compile(r"[\\`*_\[\]]")


class PhotoSlot(NamedTuple):
    sub_id: str
    species_code: str
    suffix: str


class Line(NamedTuple):
    text: str
    size: int
    photo_slot: PhotoSlot | None = None


class MessageChunk(NamedTuple):
    text: str
    slots: tuple[tuple[int, PhotoSlot], ...]


def _length(text):
    # Counting UTF-16 units also fits limits for messages containing emoji.
    return len(text.encode("utf-16-le")) // 2


def _text(value, compact=False):
    text = " ".join((value or "").splitlines())
    return text[:95] + "…" if compact and len(text) > 96 else text


def _lines_size(lines):
    return sum(line.size for line in lines) + len(lines) - 1


def telegram_parse_mode(species):
    """Use legacy Markdown for existing output and HTML for metacharacters."""
    for alert in species:
        values = [alert["comName"], *alert["locations"]]
        for obs in alert["observations"]:
            values.extend((obs["obsDt"], obs["userDisplayName"]))
        if any(_TELEGRAM_MARKDOWN.search(value or "") for value in values):
            return "HTML"
    return "Markdown"


def _escape(text, mode):
    if mode == "Discord":
        return _DISCORD_MARKDOWN.sub(r"\\\1", text)
    if mode == "HTML":
        return escape(text)
    return text


def _line(mode, text, visible):
    return Line(text, _length(text if mode == "Discord" else visible))


def _title(alert, mode, compact=False):
    name = _text(alert["comName"], compact)
    escaped = _escape(name, mode)
    if mode == "Discord":
        bold = f"**{escaped}**"
    elif mode == "HTML":
        bold = f"<b>{escaped}</b>"
    else:
        bold = f"*{escaped}*"

    counts = [obs["howMany"] for obs in alert["observations"] if obs["howMany"] is not None]
    count = ""
    if counts and max(counts) > 1:
        lo, hi = min(counts), max(counts)
        count = f" ({lo}–{hi})" if lo != hi else f" ({lo})"
    return _line(mode, f"🐦 {bold}{count}", f"🐦 {name}{count}")


def _location(text, mode):
    return _line(mode, f"📍 {_escape(text, mode)}", f"📍 {text}")


def _observation(obs, durations, mode, media_emoji, *, compact=False, track_photos=False):
    separator = " · " if mode == "Discord" else " | "
    row_prefix = "" if mode == "Discord" else "📅 "
    sub_id = obs["subId"]
    checklist_link = CHECKLIST_ID.fullmatch(sub_id or "")
    when = _text(obs["obsDt"], compact)
    try:
        start = datetime.strptime(when, "%Y-%m-%d %H:%M")
    except ValueError:
        pass
    else:
        when = separator.join((start.strftime("%b %-d"), start.strftime("%H:%M")))
        duration = durations.get(sub_id)
        elapsed = parse_iso_duration(duration) if duration else None
        if elapsed is not None:
            when += "–" + (start + elapsed).strftime("%H:%M")

    text = row_prefix + _escape(when, mode)
    visible = row_prefix + when
    if checklist_link:
        name = _text(obs["userDisplayName"], compact)
        label = _escape(name, mode)
        url = CHECKLIST_BASE_URL + sub_id
        if mode == "HTML":
            text += f'{separator}<a href="{url}">{label}</a>'
        else:
            text += f"{separator}[{label}]({url})"
        visible += separator + name
    suffix = separator + media_emoji
    photo = obs.get("hasPhoto", obs["hasRichMedia"])
    if photo:
        text += suffix
        visible += suffix
    line = _line(mode, text.rstrip(), visible.rstrip())
    if track_photos and not photo and checklist_link and obs.get("speciesCode") and "hasPhoto" in obs:
        slot = PhotoSlot(sub_id, obs["speciesCode"], suffix)
        return Line(line.text, line.size + _length(suffix), slot)
    return line


def _comment_line(escaped_text):
    text = f"> *{escaped_text.strip()}*"
    return Line(text, _length(text))


def _split_comment(comment, budget):
    """Fit a long note without cutting an escaped character in half."""
    parts = []
    markup_size = _comment_line("").size
    size = markup_size
    for character in comment:
        escaped = _escape(character, "Discord")
        units = _length(escaped)
        if size + units > budget:
            yield _comment_line("".join(parts))
            parts = []
            size = markup_size
        parts.append(escaped)
        size += units
    if parts:
        yield _comment_line("".join(parts))


def _species_blocks(alert, durations, mode, media_emoji, limit, track_photos):
    title = _title(alert, mode)
    locations = [_text(location) for location in alert["locations"]]
    location_summary = locations[0] if len(locations) == 1 else "Locations: " + ", ".join(locations)
    observations = alert["observations"]
    details = []
    for obs in observations:
        comment = _text(obs.get("comment")).strip() if mode == "Discord" else ""
        lines = [_observation(obs, durations, mode, media_emoji, track_photos=track_photos)]
        if comment:
            lines.append(_comment_line(_escape(comment, "Discord")))
        details.append((lines, comment))

    block = [title, _location(location_summary, mode)]
    for lines, _ in details:
        block.extend(lines)
    if _lines_size(block) <= limit:
        yield block
        return

    # Use each observation's location when the full species block cannot fit.
    compact_title = _title(alert, mode, compact=True)
    block = [title]
    size = title.size
    for obs, (lines, comment) in zip(observations, details):
        location = _location(_text(obs["locName"]), mode)
        entry = [location, *lines]
        added = _lines_size(entry) + 1
        if size + added > limit and len(block) > 1:
            yield block
            block = [title]
            size = title.size
        if size + added > limit:
            location = _location(_text(obs["locName"], compact=True), mode)
            detail = _observation(
                obs, durations, mode, media_emoji, compact=True, track_photos=track_photos
            )
            compact_block = [compact_title, location, detail]
            if comment:
                budget = limit - _lines_size(compact_block) - 1
                for part in _split_comment(comment, budget):
                    yield [*compact_block, part]
            else:
                yield compact_block
        else:
            block.extend(entry)
            size += added
    if len(block) > 1:
        yield block


def _message_chunk(lines):
    return MessageChunk(
        "\n".join(line.text for line in lines),
        tuple((index, line.photo_slot) for index, line in enumerate(lines) if line.photo_slot),
    )


def render_message_chunks(species, durations, mode, *, media_emoji=CAMERA_EMOJI, track_photos=False):
    limit = 2000 if mode == "Discord" else 4096
    chunks = []
    lines = []
    size = 0
    for alert in species:
        for block in _species_blocks(alert, durations, mode, media_emoji, limit, track_photos):
            block_size = _lines_size(block)
            if lines and size + 2 + block_size > limit:
                chunks.append(_message_chunk(lines))
                lines = []
                size = 0
            if lines:
                lines.append(Line("", 0))
                size += 2
            lines.extend(block)
            size += block_size
    if lines:
        chunks.append(_message_chunk(lines))
    return chunks


def render_chunks(species, durations, mode, *, media_emoji=CAMERA_EMOJI):
    return [
        chunk.text
        for chunk in render_message_chunks(species, durations, mode, media_emoji=media_emoji)
    ]
