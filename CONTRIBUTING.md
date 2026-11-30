# Contributing

Use `uv sync --locked` to install the Python 3.12 environment with test dependencies. For the notebooks in `sandbox/`, add `--group notebook`. Tests use synthetic credentials, mocked delivery requests, and temporary SQLite databases.

## Run tests

```sh
uv run --locked python -m pytest -m 'not network'
```

The optional `uv run --locked python -m pytest -m network` suite reads live eBird checklist pages. The [Discord smoke test](docs/operations.md#discord-smoke-test) sends a message to the webhook you configure, so use a test channel.

## Submit changes

- Keep changes focused and preserve the cron entry point and SQLite compatibility where possible.
- Add regression coverage for behavior changes, including restarts and partial failures when changing delivery code.
- Update [setup](docs/setup.md) or [operations](docs/operations.md) when changing configuration, commands, or recovery.
- Keep real credentials, databases, and logs out of commits.
- Use Conventional Commits, such as `feat: add Discord delivery` or `docs: document failed delivery recovery`.
