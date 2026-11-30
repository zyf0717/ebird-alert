# Operations

## Discord smoke test

Create a webhook in a test channel. Put its URL in a dedicated file at `data/discord-smoke.env` as `DISCORD_WEBHOOK_URL`. Create the `data/` directory first if this is a fresh checkout.

```sh
python -m src.test_discord data/discord-smoke.env
```

The command posts one synthetic message, headed **eBird Alert delivery test**, and prints the message ID confirmed by Discord. Check the channel for the message.

## Upgrade an existing installation

1. Pause cron and wait for any running delivery to finish. Back up `data/ebird_alerts.db` before running the new version.
2. Add the production webhook to `.env` after testing a webhook in the test channel.
3. Resume cron and confirm that the next new batch reaches the intended destinations.

The SQLite upgrade adds delivery tables alongside the existing sightings. Historical sightings stay deduplicated. A newly enabled destination starts receiving alerts when subsequent sightings are ingested.

## Delivery and recovery

Each run fetches sightings and processes queued deliveries. The queue still runs if eBird is unavailable. An overlapping invocation exits while the first holds the database lock. Check `data/ebird_alerts.log` for configuration errors, eBird failures, and delivery failures. A run reports failures with a nonzero exit status.

Transient delivery failures retry in later cron runs. Permanent errors park the failed chunk. Fix the underlying issue before making a parked chunk eligible for retry.

```sh
python -m src.recover_deliveries list
python -m src.recover_deliveries retry 42 discord
```

Replace `42` with a batch ID from the listing and choose `discord` or `telegram`. The next cron run processes the retry, preserving observation history and confirmed chunks. If a provider accepts a message but the confirmation is lost or the process exits before recording it, retrying can duplicate that chunk.

A queued job is tied to its original Telegram chat ID or Discord webhook ID. Restore that destination to resume its pending jobs. After rotating a credential for the same destination, use the recovery command if the job is parked.
