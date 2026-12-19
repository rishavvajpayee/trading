"""Tests for scripts/purge_env_history.sh and .gitignore."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "purge_env_history.sh"
FAKE = "FAKEKEYVALUE123456"


def run(cmd, cwd=None, env=None):
    """Run a command and return the completed process."""
    return subprocess.run(
        cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False
    )


def git(cwd, *args):
    """Run git in cwd and fail on error."""
    r = run(["git", *args], cwd=cwd)
    assert r.returncode == 0, r.stderr
    return r.stdout


def make_repo(tmp_path):
    """Create a repo with binance/.env committed and a second branch."""
    repo = tmp_path / "src"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "master")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "binance").mkdir()
    (repo / "binance" / ".env").write_text(
        f"BINANCE_API_KEY={FAKE}\nBINANCE_SECRET_KEY={FAKE}\n"
    )
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "-A", "-f")
    git(repo, "commit", "-q", "-m", "one")
    git(repo, "branch", "dev")
    return repo


def test_gitignore_lines():
    """Both .env and binance/.env are exact lines in .gitignore."""
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in lines
    assert "binance/.env" in lines


@pytest.mark.skipif(
    run(["git", "filter-repo", "--version"]).returncode != 0,
    reason="git-filter-repo missing",
)
def test_rewrite_and_push(tmp_path):
    """Rewrite purges the file, hides values, and push is gated."""
    repo = make_repo(tmp_path)
    work = tmp_path / "work"
    r = run(["bash", str(SCRIPT), "rewrite", str(repo), str(work)])
    assert r.returncode == 0, r.stderr
    assert FAKE not in r.stdout + r.stderr
    assert "WAITING FOR OWNER APPROVAL" in r.stdout
    assert "dev" in r.stdout and "master" in r.stdout
    mirror = work / "mirror.git"
    assert git(mirror, "log", "--all", "--oneline", "--", "binance/.env") == ""

    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    env = {k: v for k, v in os.environ.items() if k != "OWNER_APPROVAL_REF"}
    r = run(["bash", str(SCRIPT), "push", str(mirror), str(bare)], env=env)
    assert r.returncode == 2
    assert git(bare, "for-each-ref", "refs/heads") == ""

    env["OWNER_APPROVAL_REF"] = "TICKET-123"
    r = run(["bash", str(SCRIPT), "push", str(mirror), str(bare)], env=env)
    assert r.returncode == 0, r.stderr
    assert "TICKET-123" in r.stdout
    heads = git(bare, "for-each-ref", "refs/heads")
    assert "refs/heads/dev" in heads and "refs/heads/master" in heads


def test_push_requires_ref():
    """Push exits 2 without an approval reference."""
    env = {k: v for k, v in os.environ.items() if k != "OWNER_APPROVAL_REF"}
    r = run(["bash", str(SCRIPT), "push", "/tmp/nonexistent", "x"], env=env)
    assert r.returncode == 2
    assert shutil.which("bash")
