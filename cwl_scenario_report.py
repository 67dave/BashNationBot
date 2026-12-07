"""Resource-protected CWL scenario reporting."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def render():
    try:
        result = subprocess.run(
            [
                "/usr/bin/timeout", "-k", "2s", "15s",
                "/usr/bin/nice", "-n", "19",
                sys.executable,
                str(ROOT / "cwl_round_scenarios.py"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20
        )

        if result.returncode != 0:
            return (
                "WARNING: Round-end scenario analysis "
                "unavailable within resource limits."
            )

        if not result.stdout.rstrip().endswith(
            "===== ROUND-END SCENARIOS COMPLETE ====="
        ):
            return "WARNING: Incomplete round-end scenario analysis."

        return result.stdout.rstrip()

    except Exception as exc:
        return (
            "WARNING: Round-end scenario analysis unavailable. "
            + type(exc).__name__
        )


if __name__ == "__main__":
    print(render())
