"""Install checksum-pinned Kotlin/D8 tools into the ephemeral runner."""
from pathlib import Path
import hashlib, os, urllib.request, zipfile

root = Path(os.environ["RUNNER_TEMP"]) / "faith-tools"
root.mkdir(exist_ok=True)
items = [
    ("kotlin.zip", "https://github.com/JetBrains/kotlin/releases/download/v2.1.0/kotlin-compiler-2.1.0.zip", "b6698d5728ad8f9edcdd01617d638073191d8a03139cc538a391b4e3759ad297"),
    ("r8.jar", "https://storage.googleapis.com/r8-releases/raw/8.6.17/r8.jar", "10ca3ad6e7265210f535255984e4447363b688c86d2a6159ca4206bcc17a7072"),
]
for name, url, digest in items:
    dest = root / name
    urllib.request.urlretrieve(url, dest)
    if hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Checksum mismatch: {name}")
with zipfile.ZipFile(root / "kotlin.zip") as archive:
    archive.extractall(root)
for path in (root / "kotlinc/bin").iterdir():
    if not path.name.endswith(".bat"):
        path.chmod(0o755)
signing = Path(os.environ["RUNNER_TEMP"]) / "faith-ephemeral-signing"
with Path(os.environ["GITHUB_ENV"]).open("a") as env:
    env.write(f"FAITH_KOTLIN_HOME={root / 'kotlinc'}\nFAITH_R8_JAR={root / 'r8.jar'}\nFAITH_SIGNING_DIR={signing}\nANDROID_SDK_ROOT={os.environ['ANDROID_HOME']}\n")
print("Pinned Kotlin 2.1.0 and D8/R8 8.6.17 verified.")
