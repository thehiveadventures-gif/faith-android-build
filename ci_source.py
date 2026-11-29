"""Fetch a short-lived private archive without printing credentials or source contents."""
from pathlib import Path, PurePosixPath
import io, json, os, re, urllib.request, zipfile

revision = os.environ.get("FAITH_SOURCE_REVISION", "")
if not re.fullmatch(r"[0-9a-f]{40}", revision):
    raise SystemExit("A full source commit SHA is required.")
url = os.environ.get("FAITH_SOURCE_ARCHIVE_URL", "")
if not url.startswith("https://codeload.github.com/"):
    raise SystemExit("A fresh signed GitHub archive URL is required.")
root = Path(os.environ["RUNNER_TEMP"]) / "faith-private-source"
root.mkdir(mode=0o700, exist_ok=True)
try:
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(40_000_001)
    if len(data) > 40_000_000:
        raise ValueError("Archive exceeds source budget")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        prefixes = {PurePosixPath(entry.filename).parts[0] for entry in archive.infolist() if entry.filename}
        if len(prefixes) != 1:
            raise ValueError("Unexpected archive roots")
        if not any(next(iter(prefixes)).endswith("-" + suffix) for suffix in [revision, revision[:7]]):
            raise ValueError("Archive does not match requested source commit")
        for entry in archive.infolist():
            relative = PurePosixPath(entry.filename)
            if relative.is_absolute() or ".." in relative.parts or ((entry.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("Unsafe archive member")
        archive.extractall(root)
    source = root / prefixes.pop()
    if not (source / "tools/build.py").is_file():
        raise ValueError("Missing native build entry point")
except Exception:
    raise SystemExit("Private source retrieval failed. Refresh the five-minute signed archive URL and dispatch again.") from None
qa = Path(os.environ["RUNNER_TEMP"]) / "faith-qa"
qa.mkdir(mode=0o700, exist_ok=True)
with Path(os.environ["GITHUB_ENV"]).open("a") as env:
    env.write(f"FAITH_SOURCE_DIR={source}\nFAITH_QA_OUTPUT={qa}\n")
print("Private source prepared; source archive and credentials are not published.")
