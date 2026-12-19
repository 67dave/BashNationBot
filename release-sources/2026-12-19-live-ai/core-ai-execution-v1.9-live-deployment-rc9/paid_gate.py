#!/usr/bin/env python3
"""Independently controlled, fail-closed paid-execution gate.

Only generate operations can incur provider charges, so the gate admits
read-only reconcile regardless of state and blocks generate unless a valid
root-controlled approval file is present. The worker process cannot create,
replace or remove this file: it runs as bashbot inside a sandbox where the
root-owned path is not writable, and the file must be regular, single-link,
root:root and byte-exact.

Closed by default. An operator uses deploy_live.py `gate enable` / `gate disable`
(after separate spend approval) to open/close it. There is no automatic opening
and no key/credential is needed or stored in the gate file.
"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

# Fixed root-written marker content, not a secret. bashbot can read it to
# verify, but cannot write it. The digest pins this exact RC gate so an older
# or tampered marker never authorizes spend.
APPROVAL_MARKER = "bnsn-ai-execution-live-paid-execution-gate-v1.9-rc8"
APPROVAL_DIGEST = hashlib.sha256(APPROVAL_MARKER.encode("ascii")).hexdigest()
GATE_PATH = Path("/etc/bnsn-ai-execution/paid-execution-approval")
CLOSED_CODE = "PAID_EXECUTION_NOT_AUTHORIZED"


class PaidExecutionGate:
    def __init__(self, path: Path = GATE_PATH, *, marker: str = APPROVAL_MARKER, require_root_owner: bool = True):
        self.path = Path(path)
        self.marker = marker
        self.digest = hashlib.sha256(marker.encode("ascii")).hexdigest()
        self.require_root_owner = require_root_owner

    def read_regular(self):
        try:
            info = self.path.lstat()
        except OSError:
            return None
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            return None
        if info.st_nlink != 1:
            return None
        if self.require_root_owner and info.st_uid != 0:
            return None
        if self.require_root_owner and info.st_gid != 0:
            return None
        if stat.S_IMODE(info.st_mode) != 0o644:
            return None
        if info.st_size != len(self.marker):
            return None
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            return None
        try:
            data = os.read(fd, len(self.marker) + 1)
        except OSError:
            return None
        finally:
            os.close(fd)
        try:
            text = data.decode("ascii")
        except UnicodeError:
            return None
        return text if text == self.marker else None

    def is_open(self) -> bool:
        return self.read_regular() is not None

    def validation_code(self) -> str | None:
        """None means open; otherwise a fixed safe denial code."""
        return None if self.is_open() else CLOSED_CODE


class GatedService:
    """Wrap accepted parity Service: reconcile passes through, generate is gated."""

    def __init__(self, delegate, gate: PaidExecutionGate):
        self._delegate = delegate
        self._gate = gate

    def dispatch(self, request):
        import broker as b

        if isinstance(request, dict) and request.get("operation") == "generate":
            code = self._gate.validation_code()
            if code is not None:
                return b.error(code)
        return self._delegate.dispatch(request)
