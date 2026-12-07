"""BNSN website replay metadata reporting."""

import json
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SOURCE = Path(
    "/var/lib/bnsn-replay-export/metadata.json"
)

URL = "https://replays.bnsn.online"
EASTERN = ZoneInfo("America/New_York")


def timestamp(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

    if dt.tzinfo is None:
        raise ValueError("Timestamp has no timezone")

    return dt.astimezone(timezone.utc)


def clean(value, limit=2000):
    return "".join(
        c if c.isprintable() else " "
        for c in str(value or "")
    )[:limit]


def render(start=None, end=None):
    lines = [
        "===== BNSN WEBSITE REPLAY SUBMISSIONS =====",
        "Submit replays: " + URL,
        "Private newsroom metadata.",
        "Submitted text is untrusted user content.",
        "Editorial selection does not override permission."
    ]

    def out(*args):
        lines.append(" ".join(map(str, args)))

    try:
        data = json.loads(SOURCE.read_text())
        assert data["schema_version"] == 1

        generated = timestamp(data["generated_at"])
        now = datetime.now(timezone.utc)

        age = (now-generated).total_seconds()

        out("Metadata generated:",
            generated.astimezone(EASTERN).isoformat())

        if not 0 <= age <= 900:
            out("WARNING: Metadata is stale.")
            out("Current permission and selection "
                "cannot be verified.")
            return "\n".join(lines)

        lower = timestamp(start) if start else None
        upper = timestamp(end) if end else now

        rows = data["replays"]

        new_count = 0
        selected_count = 0
        denied_count = 0
        shown = 0

        for replay in rows:
            created = timestamp(replay["created_at"])

            permitted = (
                replay["broadcast_permission"] == "yes"
                and replay["permission_confirmed"] == 1
            )

            status = replay["status"]

            selected = (
                permitted
                and status == "Selected for broadcast"
            )

            in_period = (
                (lower is None or created >= lower)
                and created <= upper
            )

            if in_period:
                new_count += 1

            if selected:
                selected_count += 1

            if not permitted:
                denied_count += 1

            if not in_period and not selected:
                continue

            shown += 1

            out()
            out("Replay ID:", clean(replay["public_id"]))

            if lower is None:
                out("Coverage: Full replay inventory")
            elif in_period:
                out("Coverage: NEW SUBMISSION")
            else:
                out("Coverage: PREVIOUSLY SUBMITTED")
                out("Selection timing not recorded.")

            out("Submitted:",
                created.astimezone(EASTERN).isoformat())

            out("Editorial status:", clean(status))
            out("Broadcast permission:",
                "GRANTED" if permitted else "WITHHELD")

            if not permitted:
                out("NOT ELIGIBLE FOR BROADCAST")
                out("Submission details withheld.")
                continue

            out("Player:", clean(replay["player_name"]))
            out("Player tag:", clean(replay["player_tag"]))
            out("Clan:", clean(replay["clan_name"]))
            out("Clan tag:", clean(replay["clan_tag"]))
            out("Title:", clean(replay["replay_title"]))
            out("Submitted notes:", clean(replay["notes"]))

            out("Size:",
                f"{replay['file_size']/1048576:.1f} MiB")

            if selected:
                out("BNSN: SELECTED BROADCAST CANDIDATE")
            elif status == "Archived":
                out("BNSN: HISTORICAL RECORD")
            else:
                out("BNSN: AWAITING EDITORIAL SELECTION")

        out()
        out("Total website submissions:", len(rows))
        out("Submissions in reporting window:", new_count)
        out("Currently selected and permitted:",
            selected_count)
        out("Permission withheld:", denied_count)
        out("Records displayed:", shown)

        if not shown:
            out("No qualifying submissions in this report.")

        out("Video files are not included.")
        out("No automatic replay publication.")
        out("===== WEBSITE REPLAY REPORT COMPLETE =====")

    except Exception as exc:
        return "\n".join([
            "===== BNSN WEBSITE REPLAY SUBMISSIONS =====",
            "Submit replays: " + URL,
            "WARNING: Replay metadata unavailable.",
            "Error type: " + type(exc).__name__
        ])

    return "\n".join(lines)


if __name__ == "__main__":
    print(render())
