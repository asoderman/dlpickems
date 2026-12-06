# TODO: Replace this Python wrapper around scripts/dev.sh with something
# cleaner.
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    """Run the full-stack dev environment (see scripts/dev.sh)."""
    script = Path(__file__).resolve().parent.parent / "scripts" / "dev.sh"
    sys.exit(subprocess.call(["sh", str(script)]))
