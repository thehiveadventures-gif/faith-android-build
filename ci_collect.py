"""Whitelist generated outputs. Never publish source archives, build logs or signing material."""
from pathlib import Path
import hashlib, json, os, shutil

out = Path("release")
out.mkdir(exist_ok=True)
source = Path(os.environ.get("FAITH_SOURCE_DIR", "/nonexistent"))
for name in ["Faith-0.1.0.apk", "Faith-0.1.0.apk.sha256", "Faith-Tests.apk", "Faith-Tests.apk.sha256"]:
    path = source / "dist" / name
    if path.is_file():
        shutil.copyfile(path, out / name)
qa = Path(os.environ.get("FAITH_QA_OUTPUT", "/nonexistent"))
for pattern in ["*.json", "*.png"]:
    for path in qa.glob(pattern):
        if path.is_file() and path.stat().st_size < 10_000_000:
            shutil.copyfile(path, out / path.name)
files = [{"name": path.name, "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in sorted(out.iterdir()) if path.is_file()]
summary = {"source_revision": os.environ.get("FAITH_SOURCE_REVISION"), "workflow_status": os.environ.get("FAITH_JOB_STATUS", "unknown"), "workflow_run_id": os.environ.get("GITHUB_RUN_ID"), "signing": "ephemeral_ci_identity_not_production_update", "files": files}
(out / "ci-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
Path("release-notes.md").write_text("Automated Android verification output. The app source remains private. This build uses an ephemeral CI signing identity and is not an in-place production update. See ci-summary.json and QA reports for the actual result. No paid runners, Actions artifact storage, or caches are used.\n")
