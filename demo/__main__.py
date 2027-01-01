"""Build the installed frontend and start a fresh local synthetic workspace."""

import shutil
import subprocess

from demo.dashboard import main
from demo.runner import ROOT


def launch() -> None:
    npm = shutil.which("npm")
    if not npm or not (ROOT / "frontend/node_modules").is_dir():
        raise SystemExit("Install Node 24 and run npm ci in frontend/ first.")
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    main()


if __name__ == "__main__":
    launch()
