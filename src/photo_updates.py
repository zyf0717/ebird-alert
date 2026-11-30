"""Confirm first-photo transitions and edit existing alert messages."""

import asyncio
import json
import logging
import time

from .alert_processing import checklist_observation, has_photo
from .delivery_http import DeliveryError, retry_at
from .fetch_checklists import fetch_checklists_async
from .photo_store import (
    acknowledge_photo_edit,
    due_observations,
    due_photo_edits,
    fail_photo_edit,
    record_lookup_results,
    stage_photo_edits,
)

logger = logging.getLogger(__name__)
_MAX_CHECKLISTS = 20


def _confirm_photos(db, api_key):
    observations = due_observations(db, _MAX_CHECKLISTS)
    if not observations:
        return
    sub_ids = list(dict.fromkeys(row["subId"] for row in observations))
    checklists = asyncio.run(fetch_checklists_async(sub_ids, api_key))
    results = []
    for row in observations:
        observation = checklist_observation(
            checklists.get(row["subId"], {}), row["speciesCode"], row["obsId"]
        )
        results.append({
            "sub_id": row["subId"], "species_code": row["speciesCode"],
            "found": has_photo(observation),
        })
    record_lookup_results(db, results)


def refresh_photos(db, destinations, *, api_key=None):
    """Run one round of triggered lookups and process independently queued edits."""
    if api_key:
        _confirm_photos(db, api_key)
    stage_photo_edits(db)

    healthy = True
    deferred = set()
    for edit in due_photo_edits(db, time.time()):
        name = edit["destination"]
        destination = destinations.get(name)
        if destination is None or destination.target_id != edit["target_id"] or name in deferred:
            continue

        try:
            destination.edit(
                edit["message_id"], json.loads(edit["previous"]), json.loads(edit["payload"])
            )
        except DeliveryError as error:
            fail_photo_edit(db, edit, str(error), retry_at(error, edit["attempts"], time.time()))
            logger.warning("Photo edit for %s message %s failed: %s", name, edit["message_id"], error)
            if not error.permanent:
                healthy = False
                deferred.add(name)
        else:
            acknowledge_photo_edit(db, edit)
            logger.info("Added photo marker to %s message %s", name, edit["message_id"])
    return healthy
