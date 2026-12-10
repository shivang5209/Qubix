"""Build the downloadable Node SDK into frontend/downloads/ (served by the app and by Firebase Hosting).

Usage: python scripts/build_sdk.py      (needs npm on PATH)
"""
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "sdk" / "node"
OUT = ROOT / "frontend" / "downloads"
pkg = json.loads((SDK / "package.json").read_text())
name = f"{pkg['name']}-{pkg['version']}"

OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.glob(f"{pkg['name']}-*"):
    old.unlink()
npm = shutil.which("npm") or shutil.which("npm.cmd")
subprocess.run([npm, "pack", "--silent", "--pack-destination", str(OUT)], cwd=SDK, check=True)
with zipfile.ZipFile(OUT / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as zf:
    for file in pkg["files"] + ["package.json"]:
        zf.write(SDK / file, f"{name}/{file}")
print("built:", *sorted(p.name for p in OUT.iterdir()))
