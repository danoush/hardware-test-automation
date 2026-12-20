"""What a saved measurement says about how it was made, besides the instruments.

The bench scripts write these into every file's header, next to the
calibration's fingerprint:

- code_version(): the git commit the scripts ran from, and whether the code
  had been changed since, so a result can be traced to the exact code.
- config_fingerprint(): an ID for the limits a sweep was graded against, so
  a change to config/limits.toml shows in every file graded after it.
"""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from core.calibration import fingerprint_of

# The folders whose files change what a measurement script does.
CODE_FOLDERS = ("core", "analytics", "scripts", "config")


def code_version(
    repo_root: Path,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> str:
    """Name the commit the code came from, and say if it has changed since.

    Args:
        repo_root: The repository's top folder.
        run: The function that runs git. Normal code leaves the default;
            tests pass in a fake.

    Returns:
        "13c8930" for code exactly as committed, "13c8930 with uncommitted
        changes" if any file in CODE_FOLDERS differs from that commit or is
        new there, and "unknown" if git isn't installed or repo_root isn't a
        git checkout.
    """

    def git(*args: str) -> str:
        completed = run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return completed.stdout.strip()

    try:
        commit = git("rev-parse", "--short=7", "HEAD")
        changes = git("status", "--porcelain", "--", *CODE_FOLDERS)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return f"{commit} with uncommitted changes" if changes else commit


def config_fingerprint(config: dict) -> str:
    """12 hex digits that identify a parsed config's values.

    Comments and spacing in the file don't change it; any value does, and so
    does writing 3 as 3.0, because the values are compared as written.
    """
    return fingerprint_of(json.dumps(config, sort_keys=True, default=str))
