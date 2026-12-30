"""Run only against fresh, disposable Compose resources on a Docker host."""

import secrets
import shutil
import subprocess
from pathlib import Path


def run() -> None:
    if shutil.which("docker") is None:
        raise SystemExit("Docker with Compose v2 and Linux containers is required.")
    project = "consentgate-check-" + secrets.token_hex(8)
    compose = [
        "docker",
        "compose",
        "-p",
        project,
        "-f",
        str(Path(__file__).with_name("compose.yml")),
    ]

    def execute(*args: str) -> None:
        subprocess.run([*compose, *args], check=True)

    execute("config", "--quiet")
    execute("build")
    try:
        execute("run", "--no-deps", "--rm", "provision")
        execute("up", "-d", "--no-deps", "--wait", "--wait-timeout", "60", "gateway")
        for args in (
            ("reviewer", "reviewer", "prepare"),
            ("partner", "partner", "allow"),
            ("reviewer", "reviewer", "revoke"),
            ("partner", "partner", "revoked"),
            ("reviewer", "reviewer", "verify"),
            ("reviewer", "reviewer", "regrant"),
            ("journal-writer", "writer"),
            ("reviewer", "reviewer", "blocked"),
            ("partner", "partner", "blocked"),
        ):
            execute("run", "--no-deps", "--rm", *args)
    finally:
        # Only the fresh project named above owns these disposable volumes.
        execute("down", "--volumes")


if __name__ == "__main__":
    run()
