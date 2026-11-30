#!/usr/bin/env python3
"""Run eBird Alert and deploy passing main commits from the production checkout."""

import argparse
import fcntl
import hashlib
import json
import logging
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

UPSTREAM = "https://github.com/zyf0717/ebird-alert.git"
WORKFLOW_RUNS = "https://api.github.com/repos/zyf0717/ebird-alert/actions/workflows/ci.yml/runs"
MAIN = "refs/heads/main"
ORIGIN_MAIN = "refs/remotes/origin/main"
MANIFEST = "requirements.yml"
LAUNCHER = Path("scripts/production.py")
logger = logging.getLogger(__name__)


@contextmanager
def lock(path):
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args],
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        timeout=30,
    )


def revision(root, ref):
    return git(root, "rev-parse", ref).decode().strip()


def require_clean_main(root):
    if git(root, "branch", "--show-current").strip() != b"main":
        raise RuntimeError("Production must be on main")
    if git(root, "status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Production has tracked changes")


def ci_passed(sha):
    filters = urlencode({"branch": "main", "event": "push", "head_sha": sha, "per_page": 1})
    request = Request(
        f"{WORKFLOW_RUNS}?{filters}",
        headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
    )
    with urlopen(request, timeout=10) as response:
        runs = json.load(response)["workflow_runs"]
    return bool(runs) and all(
        runs[0].get(key) == expected
        for key, expected in (
            ("head_sha", sha),
            ("head_branch", "main"),
            ("event", "push"),
            ("status", "completed"),
            ("conclusion", "success"),
        )
    )


def environment_path(root, manifest):
    return root / "data" / "environments" / hashlib.sha256(manifest).hexdigest()


def ensure_environment(root, conda, manifest, source=None):
    prefix = environment_path(root, manifest)
    ready = prefix / ".ebird-ready"
    if ready.is_file():
        return
    if prefix.exists():
        # A previous build stopped before marking this candidate ready.
        shutil.rmtree(prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root / "data") as scratch:
        candidate = Path(scratch) / MANIFEST
        candidate.write_bytes(manifest)
        if source is None:
            args = ["env", "create", "--file", str(candidate)]
        else:
            args = ["create", "--clone", str(source), "--offline"]
        subprocess.run(
            [conda, *args, "--yes", "--prefix", str(prefix)], check=True, timeout=1200
        )
    subprocess.run(
        [conda, "run", "--prefix", str(prefix), "python", "--version"], check=True, timeout=30
    )
    ready.touch()


def install_launcher(root, source):
    installed = root / "data" / LAUNCHER.name
    if installed.is_file() and installed.read_bytes() == source:
        return
    with NamedTemporaryFile(dir=installed.parent, delete=False) as temp:
        temporary = Path(temp.name)
        try:
            temp.write(source)
            temp.close()
            os.replace(temporary, installed)
        finally:
            temporary.unlink(missing_ok=True)


def deploy(root, conda):
    state = root / "data"
    with lock(state / "deploy.lock") as deploying:
        if not deploying:
            return
        require_clean_main(root)
        current = revision(root, "HEAD")
        git(root, "fetch", "--quiet", "--no-tags", UPSTREAM, f"{MAIN}:{ORIGIN_MAIN}")
        candidate = revision(root, ORIGIN_MAIN)
        if candidate == current:
            # Retry a launcher refresh if it was interrupted after updating the checkout.
            if (root / LAUNCHER).is_file():
                install_launcher(root, (root / LAUNCHER).read_bytes())
            return
        git(root, "merge-base", "--is-ancestor", current, candidate)
        if not ci_passed(candidate):
            logger.info("Waiting for successful push CI on %s", candidate)
            return

        source = git(root, "show", f"{candidate}:{LAUNCHER}")
        compile(source, str(LAUNCHER), "exec")
        manifest = git(root, "show", f"{candidate}:{MANIFEST}")
        ensure_environment(root, conda, manifest)
        with lock(state / "alert-run.lock") as idle:
            if not idle:
                logger.info("Alert run in progress. Deployment will retry")
                return
            upstream = git(root, "ls-remote", "--exit-code", UPSTREAM, MAIN).decode().split()
            if upstream[0] != candidate:
                logger.info("Main advanced while preparing %s. Deployment will retry", candidate)
                return
            require_clean_main(root)
            if revision(root, "HEAD") != current:
                raise RuntimeError("Production HEAD changed while preparing the deployment")
            git(root, "merge", "--ff-only", "--no-overwrite-ignore", candidate)
            install_launcher(root, source)
            logger.info("Deployed %s (previous %s)", candidate, current)


def run_alerts(root, conda):
    with lock(root / "data" / "alert-run.lock") as idle:
        if not idle:
            logger.info("An alert run or deployment holds the lock")
            return 0
        prefix = environment_path(root, (root / MANIFEST).read_bytes())
        if not (prefix / ".ebird-ready").is_file():
            raise RuntimeError(f"Production environment is missing or incomplete: {prefix}")
        return subprocess.run(
            [conda, "run", "--no-capture-output", "--prefix", str(prefix), "python", "-m", "src.main"],
            cwd=root,
        ).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conda", required=True, help="Absolute path to the conda executable")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("deploy")
    bootstrap = commands.add_parser("bootstrap")
    bootstrap.add_argument("source", type=Path, help="Existing Conda environment to clone")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    (root / "data").mkdir(mode=0o700, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    try:
        if args.command == "run":
            return run_alerts(root, args.conda)
        if args.command == "deploy":
            deploy(root, args.conda)
        else:
            with lock(root / "data" / "deploy.lock") as idle:
                if not idle:
                    raise RuntimeError("A deployment is already in progress")
                ensure_environment(root, args.conda, (root / MANIFEST).read_bytes(), args.source)
    except (OSError, RuntimeError, SyntaxError, ValueError, KeyError, subprocess.SubprocessError) as error:
        logger.error("%s failed: %s", args.command, error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
