"""Test promotion using disposable Git checkouts and mocked GitHub and uv calls."""

from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts import production


def commit(repo, message):
    production.git(repo, "add", "-A")
    production.git(repo, "-c", "user.name=CI Test", "-c", "user.email=ci@example.com",
                   "commit", "-qm", message)
    return production.revision(repo, "HEAD")


@pytest.fixture
def checkouts(tmp_path, monkeypatch):
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    production.git(upstream, "init", "-q", "--initial-branch=main")
    (upstream / ".gitignore").write_text("data/\n.env\n")
    (upstream / production.LAUNCHER).parent.mkdir()
    (upstream / production.LAUNCHER).write_text("# Initial launcher\n")
    (upstream / "pyproject.toml").write_text('[project]\nname = "ebird-alerts"\n')
    (upstream / "uv.lock").write_text("version = 1\n")
    (upstream / "version").write_text("before\n")
    initial = commit(upstream, "Initial state")
    live = tmp_path / "live"
    production.git(tmp_path, "clone", "-q", str(upstream), str(live))
    (live / "data").mkdir()
    (live / ".env").write_text("SETTING=synthetic\n")
    with sqlite3.connect(live / "data/ebird_alerts.db") as db:
        db.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO alerts VALUES (1)")
    (upstream / "version").write_text("after\n")
    (upstream / production.LAUNCHER).write_text("# Updated launcher\n")
    candidate = commit(upstream, "Update main")
    monkeypatch.setattr(production, "UPSTREAM", str(upstream))
    monkeypatch.setattr(production, "ci_passed", lambda sha: sha == candidate)
    monkeypatch.setattr(production, "ensure_environment", lambda *args: None)
    return upstream, live, initial, candidate


@pytest.mark.parametrize(
    ("changes", "passing"),
    [
        (None, False),
        ({}, True),
        ({"status": "in_progress", "conclusion": None}, False),
        ({"conclusion": "failure"}, False),
        ({"event": "pull_request"}, False),
        ({"head_sha": "wrong"}, False),
    ],
)
def test_ci_requires_success_for_the_exact_push(monkeypatch, changes, passing):
    sha = "a" * 40
    run = {
        "head_sha": sha, "head_branch": "main", "event": "push",
        "status": "completed", "conclusion": "success",
    }

    def fetch(request, *, timeout):
        assert urlsplit(request.full_url).path.endswith("/actions/workflows/ci.yml/runs")
        assert parse_qs(urlsplit(request.full_url).query) == {
            "head_sha": [sha], "branch": ["main"], "event": ["push"], "per_page": ["1"]
        }
        results = [] if changes is None else [run | changes]
        return BytesIO(json.dumps({"workflow_runs": results}).encode())

    monkeypatch.setattr(production, "urlopen", fetch)
    assert production.ci_passed(sha) is passing


def test_promote_passing_head_preserves_state(checkouts):
    _, live, _, candidate = checkouts
    database = live / "data/ebird_alerts.db"
    saved_db = database.read_bytes()

    production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == candidate
    assert (live / "data/production.py").read_text() == "# Updated launcher\n"
    assert (live / ".env").read_text() == "SETTING=synthetic\n"
    assert database.read_bytes() == saved_db


def test_hold_if_ci_has_not_passed(checkouts, monkeypatch):
    _, live, initial, _ = checkouts
    monkeypatch.setattr(production, "ci_passed", lambda sha: False)
    production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial


def test_fail_closed_if_uv_cannot_sync_candidate_lockfile(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts
    updated_lockfile = b"version = 1\nrevision = 2\n"
    (upstream / "uv.lock").write_bytes(updated_lockfile)
    candidate = commit(upstream, "Change dependencies")
    monkeypatch.setattr(production, "ci_passed", lambda sha: sha == candidate)

    def fail(root, uv, files):
        assert root == live and files == ((live / "pyproject.toml").read_bytes(), updated_lockfile)
        raise subprocess.CalledProcessError(1, uv)

    monkeypatch.setattr(production, "ensure_environment", fail)
    with pytest.raises(subprocess.CalledProcessError):
        production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial


def test_do_not_promote_during_an_alert_run(checkouts):
    _, live, initial, _ = checkouts
    with production.lock(live / "data/alert-run.lock") as acquired:
        assert acquired
        production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial


def test_skip_candidate_when_main_advances(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts

    def advance(*args):
        (upstream / "version").write_text("superseded\n")
        commit(upstream, "Newer main")

    monkeypatch.setattr(production, "ensure_environment", advance)
    production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial


def test_stop_on_local_tracked_changes(checkouts):
    _, live, initial, _ = checkouts
    (live / "version").write_text("local change\n")
    with pytest.raises(RuntimeError, match="tracked changes"):
        production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial
    assert (live / "version").read_text() == "local change\n"


def test_ignored_production_files_cannot_be_overwritten(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts
    (upstream / ".env").write_text("SETTING=tracked-by-mistake\n")
    production.git(upstream, "add", "-f", ".env")
    candidate = commit(upstream, "Accidentally track a local setting")
    monkeypatch.setattr(production, "ci_passed", lambda sha: sha == candidate)

    with pytest.raises(subprocess.CalledProcessError):
        production.deploy(live, "unused-uv")
    assert production.revision(live, "HEAD") == initial
    assert (live / ".env").read_text() == "SETTING=synthetic\n"


def test_uv_sync_rebuilds_incomplete_environment_and_cron_uses_prepared_python(tmp_path, monkeypatch):
    files = (b'[project]\nname = "ebird-alerts"\n', b"version = 1\n")
    for name, content in zip(production.ENV_FILES, files, strict=True):
        (tmp_path / name).write_bytes(content)
    prefix = production.environment_path(tmp_path, files)
    prefix.mkdir(parents=True)
    (prefix / "partial").touch()
    python = prefix / "bin/python"
    ready = prefix / ".ebird-ready"
    calls = []

    def run(command, *, env=None, check=False, timeout=None, cwd=None):
        calls.append(command)
        if command[0] == "/test/uv":
            assert command[1:-1] == [
                "sync", "--locked", "--no-dev", "--python", sys.executable,
                "--no-python-downloads", "--project",
            ]
            project = Path(command[-1])
            assert tuple((project / name).read_bytes() for name in production.ENV_FILES) == files
            assert env["UV_PROJECT_ENVIRONMENT"] == str(prefix)
            assert not prefix.exists()
            prefix.mkdir()
        elif command[-1] == "import sqlite3":
            assert check and not ready.exists() and command[0] == python
        else:
            assert cwd == tmp_path and ready.is_file()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(production.subprocess, "run", run)
    production.ensure_environment(tmp_path, "/test/uv", files)
    production.ensure_environment(tmp_path, "/test/uv", files)
    assert production.run_alerts(tmp_path) == 0
    assert len(calls) == 3
    assert calls[-1] == [python, "-m", "src.main"]
