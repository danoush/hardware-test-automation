"""Tests for core/provenance.py."""

import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from analytics.limits import load_limits
from core.provenance import CODE_FOLDERS, code_version, config_fingerprint

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def fake_git(commit="13c8930\n", changes=""):
    """A stand-in for subprocess.run that answers like git: `commit` to
    rev-parse and `changes` (git status --porcelain lines) to status."""
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        stdout = commit if "rev-parse" in args else changes
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

    return run, calls


@pytest.mark.parametrize(
    "changes, expected",
    [
        ("", "13c8930"),
        (" M core/tinysa.py\n", "13c8930 with uncommitted changes"),
        ("?? scripts/new_script.py\n", "13c8930 with uncommitted changes"),
    ],
)
def test_the_version_names_the_commit_and_any_changes(changes, expected):
    run, _ = fake_git(changes=changes)
    assert code_version(Path("repo"), run=run) == expected


def test_git_is_asked_about_the_code_folders_only():
    run, calls = fake_git(commit="0571ba0\n")
    assert code_version(Path("repo"), run=run) == "0571ba0"
    assert calls == [
        ["git", "-C", "repo", "rev-parse", "--short=7", "HEAD"],
        ["git", "-C", "repo", "status", "--porcelain", "--", *CODE_FOLDERS],
    ]


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("git"),  # git isn't installed
        subprocess.CalledProcessError(128, ["git"]),  # not a git checkout
        subprocess.TimeoutExpired(["git"], 10),
    ],
)
def test_without_an_answer_from_git_the_version_is_unknown(error):
    def run(args, **kwargs):
        raise error

    assert code_version(Path("repo"), run=run) == "unknown"


@needs_git
def test_with_real_git_only_changed_code_counts(tmp_path):
    def git(*args):
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
        subprocess.run(
            ["git", "-C", str(tmp_path), *identity, *args],
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "driver.py").write_text("x = 1\n")
    (tmp_path / "README.md").write_text("notes\n")
    git("add", ".")
    git("commit", "-q", "-m", "first")

    clean = code_version(tmp_path)
    assert len(clean) == 7 and int(clean, 16) >= 0  # seven hex digits
    (tmp_path / "README.md").write_text("more notes\n")  # not code
    assert code_version(tmp_path) == clean
    (tmp_path / "core" / "driver.py").write_text("x = 2\n")
    assert code_version(tmp_path) == f"{clean} with uncommitted changes"


@needs_git
def test_with_real_git_a_folder_outside_any_checkout_is_unknown(tmp_path):
    assert code_version(tmp_path) == "unknown"


def test_the_fingerprint_ignores_comments_spacing_and_key_order():
    first = tomllib.loads(
        "[attenuators.thru]\nnominal_db = 0\ntolerance_db = 0.15\n"
        "band_hz = [50e3, 676e6]\n"
    )
    second = tomllib.loads(
        "[attenuators.thru]\n# a comment\ntolerance_db   = 0.15\nnominal_db = 0\n"
        "band_hz = [ 50e3, 676e6 ]\n"
    )
    assert config_fingerprint(first) == config_fingerprint(second)


@pytest.mark.parametrize(
    "changed",
    [
        {"attenuators": {"thru": {"nominal_db": 0, "tolerance_db": 0.16}}},
        {"attenuators": {"thru": {"nominal_db": 0.0, "tolerance_db": 0.15}}},
        {"attenuators": {"pad_3db": {"nominal_db": 0, "tolerance_db": 0.15}}},
    ],
)
def test_any_value_or_name_changes_the_fingerprint(changed):
    original = {"attenuators": {"thru": {"nominal_db": 0, "tolerance_db": 0.15}}}
    assert config_fingerprint(changed) != config_fingerprint(original)


def test_the_real_limits_file_has_a_fingerprint():
    fingerprint = config_fingerprint(load_limits())
    assert len(fingerprint) == 12 and int(fingerprint, 16) >= 0
