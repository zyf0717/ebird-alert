"""Test promotion using disposable Git checkouts and mocked GitHub and Conda calls."""

from io import BytesIO
import json
import sqlite3
import subprocess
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
    (upstream / production.MANIFEST).write_text("name: ebird-alert\n")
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

    production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == candidate
    assert (live / "data/production.py").read_text() == "# Updated launcher\n"
    assert (live / ".env").read_text() == "SETTING=synthetic\n"
    assert database.read_bytes() == saved_db


def test_hold_if_ci_has_not_passed(checkouts, monkeypatch):
    _, live, initial, _ = checkouts
    monkeypatch.setattr(production, "ci_passed", lambda sha: False)
    production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial


def test_fail_closed_if_conda_cannot_prepare_new_manifest(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts
    updated_manifest = "name: changed\n"
    (upstream / production.MANIFEST).write_text(updated_manifest)
    candidate = commit(upstream, "Change dependencies")
    monkeypatch.setattr(production, "ci_passed", lambda sha: sha == candidate)

    def fail(root, conda, manifest):
        assert root == live and manifest == updated_manifest.encode()
        raise subprocess.CalledProcessError(1, conda)

    monkeypatch.setattr(production, "ensure_environment", fail)
    with pytest.raises(subprocess.CalledProcessError):
        production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial


def test_do_not_promote_during_an_alert_run(checkouts):
    _, live, initial, _ = checkouts
    with production.lock(live / "data/alert-run.lock") as acquired:
        assert acquired
        production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial


def test_skip_candidate_when_main_advances(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts

    def advance(*args):
        (upstream / "version").write_text("superseded\n")
        commit(upstream, "Newer main")

    monkeypatch.setattr(production, "ensure_environment", advance)
    production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial


def test_stop_on_local_tracked_changes(checkouts):
    _, live, initial, _ = checkouts
    (live / "version").write_text("local change\n")
    with pytest.raises(RuntimeError, match="tracked changes"):
        production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial
    assert (live / "version").read_text() == "local change\n"


def test_ignored_production_files_cannot_be_overwritten(checkouts, monkeypatch):
    upstream, live, initial, _ = checkouts
    (upstream / ".env").write_text("SETTING=tracked-by-mistake\n")
    production.git(upstream, "add", "-f", ".env")
    candidate = commit(upstream, "Accidentally track a local setting")
    monkeypatch.setattr(production, "ci_passed", lambda sha: sha == candidate)

    with pytest.raises(subprocess.CalledProcessError):
        production.deploy(live, "unused-conda")
    assert production.revision(live, "HEAD") == initial
    assert (live / ".env").read_text() == "SETTING=synthetic\n"
