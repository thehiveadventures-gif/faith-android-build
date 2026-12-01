"""Acquire pinned private Faith source snapshots without exposing source or credentials.

Prefer a fine-grained read-only GitHub token stored as an Actions secret.
Legacy short-lived archive URLs remain a fallback during migration.
"""
from pathlib import Path, PurePosixPath
import io
import os
import re
import urllib.error
import urllib.request
import zipfile

base = Path(os.environ["RUNNER_TEMP"]) / "faith-source-v2"
base.mkdir(mode=0o700, exist_ok=True)
token = os.environ.get("FAITH_SOURCE_READ_TOKEN", "").strip()
resolved = {}

def archive_for(revision, legacy_url):
    if token:
        # API endpoint generates a fresh archive redirect for every run.
        request = urllib.request.Request(
            "https://api.github.com/repos/thehiveadventures-gif/faith-screenlife/zipball/" + revision,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "faith-private-source-ci",
            },
        )
    elif legacy_url.startswith("https://codeload.github.com/"):
        request = urllib.request.Request(legacy_url)
    else:
        raise ValueError("Private source authentication is not configured")
    # urllib follows GitHub's short-lived archive redirect immediately.
    # Never emit request URLs, response bodies, or exception strings to logs.
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(45_000_001)
    if len(data) > 45_000_000:
        raise ValueError("Source archive exceeds budget")
    return data

for kind, key in [("current", "FAITH_SOURCE"), ("old", "FAITH_OLD_SOURCE")]:
    revision = os.environ[key + "_REVISION"]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise SystemExit("Invalid source revision")
    try:
        data = archive_for(revision, os.environ.get(key + "_ARCHIVE_URL", ""))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            prefixes = {PurePosixPath(item.filename).parts[0] for item in entries if item.filename}
            if len(prefixes) != 1:
                raise ValueError("Multiple archive roots")
            prefix = prefixes.pop()
            # GitHub zipball archive roots include the commit's short SHA.
            if not any(prefix.endswith("-" + revision[:n]) for n in (7, 40)):
                raise ValueError("Wrong source revision")
            for entry in entries:
                p = PurePosixPath(entry.filename)
                if p.is_absolute() or ".." in p.parts or ((entry.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ValueError("Unsafe archive entry")
            dest = base / kind
            dest.mkdir(mode=0o700, exist_ok=True)
            archive.extractall(dest)
        resolved[kind] = dest / prefix
    except Exception:
        raise SystemExit(
            "Private source download failed. Check read-only token access to faith-screenlife "
            "or refresh legacy archive links."
        ) from None

qa = Path(os.environ["RUNNER_TEMP"]) / "faith-qa-v2"
qa.mkdir(exist_ok=True)
with Path(os.environ["GITHUB_ENV"]).open("a") as env:
    env.write(
        "FAITH_SOURCE_DIR=" + str(resolved["current"]) + "\n"
        + "FAITH_OLD_SOURCE_DIR=" + str(resolved["old"]) + "\n"
        + "FAITH_QA_OUTPUT=" + str(qa) + "\n"
    )
print("Both exact private revisions prepared. Source and credentials remain private.")
