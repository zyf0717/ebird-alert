# eBird Alerts

eBird Alerts fetches notable sightings in Singapore and sends new observations to Telegram, Discord, or both. Alerts are grouped by species and ordered by rarity. SQLite deduplicates sightings and tracks delivery progress for each destination.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) on a Unix-like host. From the repository root, create the locked Python 3.12 environment and copy the example settings.

```sh
uv sync --locked --no-dev
cp -n .env.example .env
```

Set `EBIRD_API_KEY` and configure at least one destination in `.env`. Telegram requires both `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Discord requires `DISCORD_WEBHOOK_URL`.

Run one fetch and delivery cycle with your configured destinations.

```sh
uv run --locked --no-dev python -m src.main
```

## Documentation

- [Setup](docs/setup.md) covers credentials, channel permissions, and cron scheduling.
- [Operations](docs/operations.md) covers the Discord smoke test, database upgrades, and failed delivery recovery.
- [Contributing](CONTRIBUTING.md) covers development and testing.

Project code and documentation are available under the [MIT License](LICENSE). eBird data use is governed by the [eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/).
