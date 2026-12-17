"""Standalone Core lifecycle. Importing this module performs no collection."""
import argparse
import asyncio
import fcntl
import logging
import os
from pathlib import Path
import re
import resource
import time
import stat
import sys

APP = Path("/opt/bash-nation-bot")
MARKER = Path("/etc/bnsn-core-collectors.external")
STATE = Path("/var/lib/bnsn-core-collectors")
LOG = logging.getLogger("core-collectors")

class CollectorError(RuntimeError):
    pass

def external_enabled(marker=MARKER):
    try:
        st = marker.lstat()
        return (stat.S_ISREG(st.st_mode) and st.st_uid == 0
                and not st.st_mode & 0o022 and marker.read_bytes() == b"external-v1\n")
    except OSError:
        return False

def config(app=APP):
    from dotenv import dotenv_values
    values = dotenv_values(app / ".env", interpolate=False)
    token = values.get("COC_API_TOKEN")
    tag = values.get("CLAN_TAG")
    if not token or "${" in token or tag != "#YOURCLANTAG":
        raise CollectorError("Missing or invalid Core API configuration")
    return token, tag

class API:
    def __init__(self, token):
        self.token = token

    async def get(self, endpoint):
        import aiohttp
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=20)
            ) as session:
                async with session.get(
                    "https://api.clashofclans.com/v1/" + endpoint,
                    headers={"Authorization": "Bearer " + self.token,
                             "Accept": "application/json"},
                    allow_redirects=False
                ) as response:
                    if response.status != 200:
                        raise CollectorError(f"Clash API returned HTTP {response.status}")
                    data = await response.json()
                    if not isinstance(data, dict):
                        raise CollectorError("Unexpected API response")
                    return data
        except (aiohttp.ClientError, TimeoutError):
            raise CollectorError("Clash API request failed") from None

async def invoke(job, tracking, coc_get, clan_tag):
    if job == "wars":
        await tracking.collect_wars(coc_get, clan_tag)
    elif job == "players":
        try:
            count = await tracking.collect_players(coc_get, clan_tag)
            LOG.info("Saved %s player profiles", count)
        except Exception:
            tracking.record_check("Players", False, "Standalone player collection failed")
            raise
    else:
        raise ValueError("Unknown collector job")

def run(job):
    if not external_enabled():
        raise CollectorError("External collection ownership not activated")
    if job not in ("wars", "players"):
        raise CollectorError("Unknown collector job")
    # The state directory is pre-created by systemd, not by the Discord bot.
    with (STATE / (job + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            LOG.warning("Collection skipped: job already running")
            return 1
        token, tag = config()
        sys.path.insert(0, str(APP))
        import tracking
        asyncio.run(invoke(job, tracking, API(token).get, tag))
        LOG.info("%s invocation finished; inspect tracking_checks for actual source success", job)
    return 0

def main():
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("job", choices=("wars", "players"))
    args = parser.parse_args()
    started = time.monotonic()
    outcome = "failed"
    try:
        result = run(args.job)
        outcome = "finished" if result == 0 else "failed"
        return result
    except Exception as exc:
        # Do not log raw exceptions or configuration values.
        LOG.error("Collector invocation failed (%s)", type(exc).__name__)
        return 1
    finally:
        LOG.info("COLLECTOR_METRICS job=%s outcome=%s duration_seconds=%.3f peak_rss_kib=%d", args.job, outcome, time.monotonic()-started, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)

if __name__ == "__main__":
    raise SystemExit(main())
