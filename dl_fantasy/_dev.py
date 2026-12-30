"""``uv run dev``: build the frontend, update the database and start both servers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from dl_fantasy import db

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"


def _step(message: str) -> None:
    print(f"==> {message}", flush=True)


def _build_frontend(npm: str) -> None:
    _step("Installing frontend dependencies")
    subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
    _step("Compiling frontend (type-check + build)")
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)


def _serve(npm: str) -> int:
    _step("Starting the backend on :8000 and the frontend dev server on :5173")
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "dl_fantasy.app:app", "--reload"]
    )
    try:
        return subprocess.call([npm, "run", "dev"], cwd=FRONTEND)
    finally:
        backend.terminate()
        backend.wait()


def main() -> None:
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("npm was not found. Install Node.js first: https://nodejs.org")
    # The database's default path is relative.
    os.chdir(ROOT)
    try:
        _build_frontend(npm)
        _step("Updating the database")
        db.upgrade()
        sys.exit(_serve(npm))
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except KeyboardInterrupt:
        sys.exit(130)
