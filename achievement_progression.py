"""Evidence-based progression achievement candidates."""

import sqlite3

from pathlib import Path
from contextlib import closing

import achievement_tracker as tracker

BASE = Path(__file__).resolve().parent

MAIN = BASE / "data/clan.db"
FAMILY = BASE / "data/family/players.db"


def connect(path):

    return sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )


def candidates():

    results = []

    models = (
        (
            MAIN,
            "player_upgrade_history",
            "player_level_current",
            "previous_level",
            False
        ),
        (
            FAMILY,
            "upgrades",
            "current_levels",
            "old_level",
            True
        )
    )

    for path, upgrades, levels, old_column, family in models:

        clan_column = (
            "u.clan_tag"
            if family else "'#YOURCLANTAG'"
        )

        with closing(connect(path)) as db:

            rows = db.execute(f"""
                SELECT
                    u.id,
                    {clan_column},
                    u.player_tag,
                    u.player_name,
                    u.category,
                    u.village,
                    u.item,
                    u.{old_column},
                    u.new_level,
                    u.previous_observation,
                    u.detected_at,
                    c.level,
                    c.max_level,
                    c.observed_at
                FROM {upgrades} u
                LEFT JOIN {levels} c
                    ON c.player_tag=u.player_tag
                    AND c.category=u.category
                    AND c.village=u.village
                    AND c.item=u.item
                ORDER BY u.detected_at, u.id
            """).fetchall()

        for row in rows:

            (
                source_id, clan, tag, name,
                category, village, item,
                old, new, previous, detected,
                current, maximum, observed
            ) = row

            if clan not in tracker.CLANS:
                continue

            if not tag or not item or not detected:
                continue

            if old is None or new is None or new <= old:
                continue

            name = name or tag

            normalized = "".join(
                char for char in item.casefold()
                if char.isalnum()
            )

            town_hall = normalized in (
                "townhall",
                "townhalllevel"
            )

            verified_max = (
                maximum is not None
                and current == maximum
                and new == maximum
                and old < maximum
                and observed == detected
                and category in (
                    "hero", "troop", "spell",
                    "equipment", "pet"
                )
            )

            if town_hall:

                award = "Rising Power"

                headline = (
                    f"{name} advances to TH{new}"
                )

            elif verified_max:

                award = "Maxed Out"

                headline = (
                    f"{name} maxes {item}"
                )

            else:

                award = "Power Watch"

                headline = (
                    f"{name} upgrades {item}"
                )

            results.append({
                "id": tracker.achievement_id(
                    "progression",
                    clan,
                    tag,
                    category,
                    village,
                    item,
                    old,
                    new,
                    detected
                ),
                "category": award,
                "clan_tag": clan,
                "player_tag": tag,
                "player_name": name,
                "headline": headline,
                "detail": (
                    f"{item}: Level {old} to {new} "
                    f"(+{new-old})"
                ),
                "detected_at": detected,
                "evidence": {
                    "source": upgrades,
                    "source_id": source_id,
                    "item": item,
                    "category": category,
                    "village": village,
                    "previous_level": old,
                    "new_level": new,
                    "previous_observation": previous,
                    "detected_at": detected,
                    "verified_max": verified_max,
                    "maximum_observed": maximum,
                    "maximum_observed_at": observed
                }
            })

    return results
