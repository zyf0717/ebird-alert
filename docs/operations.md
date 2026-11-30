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

## Automatic production updates

GitHub Actions runs the offline test suite on pull requests and on pushes to `main`. On the production host, a separate cron job checks the current `main` commit every five minutes and promotes it after that exact push passes CI. The host reads public GitHub data over HTTPS using its existing outbound network access.

The deployment command fast-forwards the production checkout in place. The alert job and deployer share a lock, so deployment waits for a gap between alert runs. The production `.env` and `data/` carry forward. Conda environments live under `data/environments/` and are selected by the contents of `requirements.yml`. A dependency change builds a new environment before the checkout advances.

### Install the production launcher

Run these commands from a checkout that contains `scripts/production.py`. Adjust the paths for the target host. The existing production Conda environment is the source for the first dedicated environment.

```sh
prod="$HOME/services/ebird-alert"
conda_exe="$HOME/miniconda3/bin/conda"
install -d -m 700 "$prod/data"
install -m 700 scripts/production.py "$prod/data/production.py"
/usr/bin/python3 "$prod/data/production.py" --conda "$conda_exe" \
  bootstrap "$HOME/miniconda3/envs/ebird-alert"
```

Back up the current crontab, then route the five-minute alert entry through the launcher and add a deployment check two minutes later. Substitute absolute paths in cron.

```cron
*/5 * * * * /usr/bin/python3 /path/to/ebird-alert/data/production.py --conda /path/to/conda run
2-59/5 * * * * /usr/bin/python3 /path/to/ebird-alert/data/production.py --conda /path/to/conda deploy >> /path/to/ebird-alert/data/deploy.log 2>&1
```

Check `data/deploy.log` for deployed SHAs and errors. Pending or failed CI, an unavailable GitHub API, or a failed environment build leaves the existing release active. To roll back, revert the faulty change on `main`. The revert follows the same CI and deployment process.

## Delivery and recovery

Each run fetches sightings and processes queued deliveries. The queue still runs if eBird is unavailable. An overlapping invocation exits while the first holds the database lock. Check `data/ebird_alerts.log` for configuration errors, eBird failures, and delivery failures. A run reports failures with a nonzero exit status.

Transient delivery failures retry in later cron runs. Permanent errors park the failed chunk. Fix the underlying issue before making a parked chunk eligible for retry.

```sh
python -m src.recover_deliveries list
python -m src.recover_deliveries retry 42 discord
```

Replace `42` with a batch ID from the listing and choose `discord` or `telegram`. The next cron run processes the retry, preserving observation history and confirmed chunks. If a provider accepts a message but the confirmation is lost or the process exits before recording it, retrying can duplicate that chunk.

A queued job is tied to its original Telegram chat ID or Discord webhook ID. Restore that destination to resume its pending jobs. After rotating a credential for the same destination, use the recovery command if the job is parked.


## Photo markers on existing alerts

Alerts sent after this feature is enabled show the photo marker when the eBird checklist reports a photo for that sighting. If photos are added later, a change from false to true in the five-minute feed’s media flag triggers a checklist lookup. The app checks up to 20 triggered checklists per run and makes up to three attempts per trigger. A photo can be missed if the media flag stays set or the sighting leaves the feed before it changes.

When a photo is confirmed, the app edits the original message to add `:togger:` in Discord or 📷 in Telegram. Discord uses 📷 when the custom emoji is unavailable in configuration. Automatic edits preserve Discord text changed outside the app. Telegram updates are based on the text saved at delivery.
