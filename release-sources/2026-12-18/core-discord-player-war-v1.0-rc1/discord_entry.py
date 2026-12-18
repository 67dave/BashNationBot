"""Core-owned home-CWL Discord pilot; reuse installed Family v1.2 query engine."""
import json
import os
import pwd
import socket
import sqlite3
import struct
import sys
import time
from pathlib import Path

# Isolated interpreter (-I) intentionally ignores environment module paths.
if __name__ == "__main__":
    sys.path.insert(0, "/opt/bnsn-player-war")
import player_war_gateway as core

HOME = "#YOURCLANTAG"
MAX_REQUEST = 4096
READ_SECONDS = 4
MAX_RESPONSE = 4 * 1024 * 1024
PEER = "bnsn-discord"

def error(code):
    return {"schema_version": 1, "ok": False, "error": code}

def read_request(sock):
    """Bound the complete read, including LF, not each received chunk."""
    deadline = time.monotonic() + READ_SECONDS
    data = b""
    while b"\n" not in data:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("read deadline")
        sock.settimeout(remaining)
        part = sock.recv(min(1024, MAX_REQUEST + 1 - len(data)))
        if not part:
            raise ValueError("missing LF")
        data += part
        if len(data) > MAX_REQUEST:
            raise ValueError("request bound")
    line, rest = data.split(b"\n", 1)
    if rest:
        raise ValueError("multiple frames")
    return core.decode(line)

def scope_allowed(d):
    # First consumer is historical home-clan CWL player history only.
    return d["clan_tag"] == HOME and d["operation"] == "player_history" and d.get("war_type") == "CWL"

def check_result(result, request):
    if not isinstance(result, dict) or type(result.get("schema_version")) is not int or result["schema_version"] != 1:
        raise ValueError("invalid result schema")
    if result.get("visibility") != "PRIVATE_BACKEND" or any(result.get(k) != request[k]
             for k in ("clan_tag", "war_type", "season")):
        raise ValueError("invalid result scope")
    return {"schema_version": 1, "ok": True, "result": result}

def serve(sock, allowed_uid, query=None):
    """Authenticate peer before reading. No direct SQL, writes or API calls."""
    if query is None:
        query = core.query
    try:
        _, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
        if uid != allowed_uid:
            response = core.encode(error("UNAUTHORIZED"))
        else:
            try:
                request = read_request(sock)
            except (ValueError, TypeError, UnicodeError, RecursionError, OSError):
                response = core.encode(error("INVALID_REQUEST"))
            else:
                if not scope_allowed(request):
                    response = core.encode(error("UNAUTHORIZED"))
                else:
                    try:
                        response = core.encode(check_result(query(request, core.DB), request))
                        if len(response) > MAX_RESPONSE:
                            raise ValueError("response bound")
                    except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, OSError, RecursionError, OverflowError, RuntimeError):
                        response = core.encode(error("QUERY_UNAVAILABLE"))
        sock.settimeout(4)
        sock.sendall(response)
    except OSError:
        pass

def main():
    uid = pwd.getpwnam(PEER).pw_uid
    if uid == 0:
        raise RuntimeError("unsafe consumer identity")
    with socket.socket(fileno=os.dup(0)) as sock:
        serve(sock, uid)

if __name__ == "__main__":
    main()
