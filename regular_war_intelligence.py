"""Basic family regular-war collection and reporting."""

import json
import sys
import hashlib
import time
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
DATA = BASE / "data/regular_wars"

CLANS = {
    "#YOURCLANTAG": "BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
}

VERSION = "A1"


def now():
    return datetime.now(timezone.utc)


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect():

    from dotenv import dotenv_values
    from family_intelligence import api_get
    from urllib.parse import quote

    token = dotenv_values(
        BASE / ".env"
    ).get("COC_API_TOKEN")

    if not token:
        raise RuntimeError("API token unavailable")

    observations = DATA / "observations"
    observations.mkdir(parents=True, exist_ok=True)

    for tag, name in CLANS.items():

        key = tag.lstrip("#")
        latest = DATA / (key + "-latest.json")
        health = DATA / (key + "-health.json")

        try:
            raw = api_get(
                "/clans/" + quote(tag, safe="") +
                "/currentwar",
                token
            )

            if not isinstance(raw, dict):
                raise ValueError("Invalid API response")

            state = raw.get("state")

            if state not in (
                "notInWar",
                "preparation",
                "inWar",
                "warEnded"
            ):
                raise ValueError("Unknown war state")

            if state != "notInWar":
                sides = [
                    raw.get("clan", {}),
                    raw.get("opponent", {})
                ]

                if tag not in [
                    side.get("tag") for side in sides
                ]:
                    raise ValueError("Clan tag mismatch")

                if not raw.get("endTime"):
                    raise ValueError("Missing war end time")

            fingerprint = hashlib.sha256(
                json.dumps(
                    raw,
                    sort_keys=True
                ).encode()
            ).hexdigest()

            observed = now()

            record = {
                "observed_at": observed.isoformat(),
                "clan_tag": tag,
                "fingerprint": fingerprint,
                "source": "currentwar",
                "raw": raw,
            }

            previous = (
                read_json(latest)
                if latest.exists() else {}
            )

            if fingerprint != previous.get(
                "fingerprint"
            ):
                stamp = observed.strftime(
                    "%Y%m%d-%H%M%S-%f"
                )

                write_json(
                    observations /
                    f"{key}-{stamp}.json",
                    record
                )

            write_json(latest, record)

            write_json(health, {
                "success": True,
                "checked_at": observed.isoformat()
            })

            print(name, "|", state, "| OK")

        except Exception as exc:

            write_json(health, {
                "success": False,
                "checked_at": now().isoformat(),
                "error": type(exc).__name__,
            })

            print(
                name,
                "| COLLECTION FAILED:",
                type(exc).__name__
            )

        time.sleep(0.5)


def report():

    print("Regular War Intelligence", VERSION)
    print("Scope: Four family clans")
    print("Source: Archived regular current-war data")
    print("Generated UTC:", now().isoformat())

    for tag, name in CLANS.items():

        key = tag.lstrip("#")
        latest = DATA / (key + "-latest.json")
        health = DATA / (key + "-health.json")

        print("\nCLAN:", name)
        print("Clan tag:", tag)

        if not latest.exists():
            print("State: unavailable")
            continue

        record = read_json(latest)
        war = record["raw"]

        observed = datetime.fromisoformat(
            record["observed_at"]
        )

        age = (now() - observed).total_seconds()

        status = (
            read_json(health)
            if health.exists() else {}
        )

        fresh = (
            age <= 900
            and status.get("success") is True
        )

        state = war.get("state", "unknown")

        print("State:", state)
        print("Observed UTC:", observed.isoformat())
        print("Observation age seconds:", int(age))
        print(
            "Data status:",
            "CURRENT" if fresh else "STALE"
        )

        if state not in (
            "preparation", "inWar", "warEnded"
        ):
            continue

        own = war.get("clan", {})
        enemy = war.get("opponent", {})

        if own.get("tag") != tag:
            own, enemy = enemy, own

        size = war.get("teamSize")
        allowed = war.get("attacksPerMember")

        print("Opponent:", enemy.get("name"))
        print("Opponent tag:", enemy.get("tag"))
        print("War size:", size)
        print("Attacks per member:", allowed)
        print("War start UTC:", war.get("startTime"))
        print("War end UTC:", war.get("endTime"))

        for label, team in (
            ("Clan", own),
            ("Opponent", enemy)
        ):
            used = team.get("attacks")

            print(label + " stars:",
                  team.get("stars"))

            print(label + " destruction:",
                  team.get("destructionPercentage"))

            print(label + " attacks used:", used)

            if all(
                isinstance(v, int)
                for v in (size, allowed, used)
            ):
                total = size * allowed

                print(label + " attack allowance:", total)

                if 0 <= used <= total:
                    remaining = (
                        0 if state == "warEnded"
                        else total - used
                    )
                    print(
                        label + " attacks remaining:",
                        remaining
                    )
                    print(
                        label + " unused attack slots:",
                        total - used
                    )

        attacks = [
            attack
            for member in own.get("members", [])
            for attack in member.get("attacks", [])
        ]

        print("Clan triple attacks:",
              sum(a.get("stars") == 3
                  for a in attacks))

    print("\nEND REGULAR WAR INTELLIGENCE")


if __name__ == "__main__":
    if "--collect" in sys.argv:
        collect()
    else:
        report()
