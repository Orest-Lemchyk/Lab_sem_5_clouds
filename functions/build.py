import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
SRC = ROOT / "src"

shutil.rmtree(BUILD, ignore_errors=True)
BUILD.mkdir()

subprocess.check_call(
    [
        sys.executable, "-m", "pip", "install",
        "-r", str(ROOT / "requirements.txt"),
        "-t", str(BUILD),
        "--platform", "manylinux2014_x86_64",
        "--platform", "manylinux_2_28_x86_64",
        "--implementation", "cp",
        "--python-version", "3.12",
        "--only-binary=:all:",
        "--upgrade",
        "--quiet",
    ]
)

for item in SRC.iterdir():
    if item.name == "__pycache__":
        continue
    if item.is_dir():
        shutil.copytree(item, BUILD / item.name, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(item, BUILD / item.name)

for cache in BUILD.rglob("__pycache__"):
    shutil.rmtree(cache, ignore_errors=True)

size = sum(f.stat().st_size for f in BUILD.rglob("*") if f.is_file())
print(f"Build ready: {BUILD} ({size / 1024 / 1024:.1f} MB)")
