"""Export only approved metadata fields for BNSN."""

import json
import os
import sqlite3
import tempfile

from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

SOURCE = Path(
    "/var/lib/bnsn-replay-center/replays.sqlite3"
)

DEST = Path(
    "/var/lib/bnsn-replay-export/metadata.json"
)

FIELDS = (
    "public_id",
    "player_name",
    "player_tag",
    "clan_name",
    "clan_tag",
    "replay_title",
    "notes",
    "file_size",
    "broadcast_permission",
    "permission_confirmed",
    "status",
    "created_at"
)

with closing(sqlite3.connect(
    SOURCE.as_uri() + "?mode=ro",
    uri=True,
    timeout=15
)) as db:

    db.row_factory = sqlite3.Row

    rows = db.execute(
        "SELECT " + ", ".join(FIELDS)
        + " FROM replays ORDER BY created_at DESC"
    ).fetchall()

payload = {
    "schema_version": 1,
    "generated_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "submission_url": "https://replays.bnsn.online",
    "replays": [dict(row) for row in rows]
}

fd, temporary = tempfile.mkstemp(
    prefix=".metadata-",
    dir=DEST.parent
)

try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(
            payload,
            f,
            ensure_ascii=False,
            indent=2
        )

        f.flush()
        os.fsync(f.fileno())
        os.fchmod(f.fileno(), 0o640)

    os.replace(temporary, DEST)

finally:
    if os.path.exists(temporary):
        os.unlink(temporary)

print(
    "PASS: Exported",
    len(rows),
    "replay metadata records."
)
