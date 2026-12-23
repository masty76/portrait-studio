"""Release-Takt im pre-push-Hook (scripts/git-hooks/pre-push): höchstens ein Code-Push pro Tag auf einen Branch,
Doku unbegrenzt, Ausnahme PS_PUSH_REASON=security|maintainer; Geheimnis-Schutz bleibt. Wegwerf-Repos in tmp_path."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "scripts/git-hooks/pre-push"
pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git fehlt")


def git(cwd, *args, env=None, check=True):
    base = {k: v for k, v in os.environ.items() if k != "PS_PUSH_REASON"}   # Ausnahme nur, wenn der Test sie setzt
    e = {**base, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
         "GIT_COMMITTER_EMAIL": "t@t", **(env or {})}
    return subprocess.run(["git", *args], cwd=cwd, env=e, capture_output=True, text=True, check=check)


@pytest.fixture
def repo(tmp_path):
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    (work / ".git/hooks/pre-push").symlink_to(HOOK)
    git(work, "remote", "add", "origin", str(remote))
    return work


def commit(work, name, text="x"):
    (work / name).parent.mkdir(parents=True, exist_ok=True)
    (work / name).write_text(text)
    git(work, "add", "-A"); git(work, "commit", "-qm", name)


def push(work, env=None):
    return git(work, "push", "-q", "origin", "main", env=env, check=False)


def test_second_code_push_same_day_blocked_docs_allowed(repo):
    commit(repo, "app.py", "1")
    assert push(repo).returncode == 0
    commit(repo, "docs/HANDBUCH.md", "doku")
    assert push(repo).returncode == 0                     # nur Doku: erlaubt
    commit(repo, "app.py", "2")
    r = push(repo)
    assert r.returncode != 0 and "Release-Takt" in r.stderr
    assert push(repo, {"PS_PUSH_REASON": "security"}).returncode == 0   # Sicherheitsfix: erlaubt


def test_new_day_allows_push(repo):
    commit(repo, "app.py", "1")
    assert push(repo).returncode == 0
    (repo / ".git/ps-last-code-push").write_text("2000-01-01\n")       # gestern gepusht
    commit(repo, "app.py", "2")
    assert push(repo).returncode == 0


def test_secret_still_blocked(repo):
    commit(repo, "conf.py", "KEY = 'sk-proj-" + "a" * 30 + "'")
    r = push(repo, {"PS_PUSH_REASON": "maintainer"})
    assert r.returncode != 0 and "API-Key" in r.stderr
