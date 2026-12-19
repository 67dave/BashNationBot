#!/usr/bin/env python3
"""AI-EXEC-001 v1.9 reversible live-gateway deployment candidate.

PREPARATION ONLY until separate Infrastructure/operator activation approval.
Modes:
  dry-run                         read-only plan; no key read, no provider/DNS request
  install --activation-approved-live-gateway   future authorized operator only
  rollback RECEIPT --operator-approved          explicit operator rollback to preview

Installer never reads the provider credential value. It stops the accepted
preview socket only during a future authorized install and restores the
untouched preview configuration on rollback. Canonical SQLite is backed up
consistently before cutover but is NEVER restored over live data on rollback:
usage rows and unresolved receipts are retained.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import ipaddress
import json
import os
import pwd
import grp
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import live_preflight  # noqa: E402
from live_entry import CORE_FILE_SHA, EDITORIAL_SHA, CONSUMER, WORKER  # noqa: E402

PREVIEW_SOCKET = "bnsn-ai-execution-website.socket"
LIVE_SOCKET = "bnsn-ai-execution-live.socket"
LIVE_WORKER = "bnsn-ai-execution-live@.service"
EGRESS_DIR = LIVE_WORKER + ".d"
EGRESS_FILE = "10-egress.conf"
HOST = "api.openai.com"
APP_FILES = (
    "broker.py", "parity.py", "reconciliation.py", "receipts.py", "transport.py",
    "website_contract.py", "reference/editorial_v0113.py", "live_entry.py",
    "live_preflight.py", "backup_live.py", "paid_gate.py",
)
RUNTIME_SHA = {
    "broker.py": "77c29b0927541230cc4b1fbe2e47ad0e4d402ea4874d4ed93d6b45d50755a8aa",
    "parity.py": "60ad7f74cac7c6e4a6b0488909055ec1bbf70fb42c6bdb8f390ae62eeb36f1da",
    "reconciliation.py": "64cbd0696f418a59f2ecc4cf8ff29fbf1b987fc3cce9cf8926883552e53f31f4",
    "receipts.py": "a9f27792881741f0a440d8701aa96cafb2e1dcbcaaed4988356c72d77ca6caba",
    "transport.py": "89468ce7d315f7c7502bca2dc4f0bc74223eb806b7404048bf49ca8b67970b1d",
    "website_contract.py": "97cb4a792da4a730233ff8b96dadd798862eab2de091441999b0ab1669de52b2",
    "reference/editorial_v0113.py": EDITORIAL_SHA,
}


class DeployError(RuntimeError):
    """Fixed safe code; no secrets/content in diagnostics."""


def need(ok: object, code: str) -> None:
    if not ok:
        raise DeployError(code)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_code(exc: BaseException) -> str:
    if isinstance(exc, DeployError):
        return str(exc)
    return type(exc).__name__


class Paths:
    def __init__(self, root: Path | str = "/"):
        r = Path(root)
        self.root = r
        self.app = r / "opt/bnsn-ai-execution"
        self.state = r / "var/lib/bnsn-ai-execution"
        self.unitdir = r / "etc/systemd/system"
        self.egress_dir = self.unitdir / EGRESS_DIR
        self.egress_file = self.egress_dir / EGRESS_FILE
        self.socket = r / "run/bnsn-ai-execution-website.sock"
        self.credential = r / "etc/bnsn-ai-execution/provider-key"
        self.gate = r / "etc/bnsn-ai-execution/paid-execution-approval"
        self.rollback_parent = r / "root"
        self.canonical = r / "opt/bash-nation-bot/data/clan.db"
        self.preview_receipts = r / "var/lib/bnsn-ai-execution-preview/receipts"
        self.preview_socket_unit = self.unitdir / PREVIEW_SOCKET
        self.preview_worker_unit = self.unitdir / "bnsn-ai-execution-website@.service"
        self.live_socket_unit = self.unitdir / LIVE_SOCKET
        self.live_worker_unit = self.unitdir / LIVE_WORKER


def verify_package(root: Path = ROOT) -> None:
    """Verify distributable manifest and exact accepted runtime pins."""
    manifest = root / "SHA256SUMS"
    lines = manifest.read_text().splitlines()
    need(bool(lines), "PACKAGE_MANIFEST_EMPTY")
    for line in lines:
        want, name = line.split("  ", 1)
        p = Path(name)
        need(not p.is_absolute() and ".." not in p.parts, "PACKAGE_MANIFEST_UNSAFE")
        f = root / p
        need(f.is_file() and not f.is_symlink(), "PACKAGE_FILE_MISSING")
        need(sha(f) == want, "PACKAGE_CHECKSUM_MISMATCH")
    for name, expected in RUNTIME_SHA.items():
        f = root / "runtime" / name
        need(f.is_file() and not f.is_symlink() and sha(f) == expected, "ACCEPTED_RUNTIME_PIN_MISMATCH")


def _write_json(path: Path, value: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as out:
        json.dump(value, out, indent=2, sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def sqlite_backup(source: Path, destination: Path) -> dict:
    """Consistent SQLite online backup into root-private destination; no row output."""
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as src:
            with contextlib.closing(sqlite3.connect(destination)) as dst:
                src.backup(dst, pages=256, sleep=0.05)
                dst.execute("PRAGMA query_only=ON")
                integrity = dst.execute("PRAGMA quick_check").fetchone()[0]
        need(integrity == "ok", "CANONICAL_BACKUP_INTEGRITY_FAILED")
    except BaseException:
        with contextlib.suppress(OSError):
            destination.unlink()
        raise
    destination.chmod(0o600)
    return {"status": "CONSISTENT_BACKUP_VERIFIED", "bytes": destination.stat().st_size, "sha256": sha(destination), "integrity": integrity}


def addresses_for_provider(resolver=socket.getaddrinfo, host: str = HOST) -> list[str]:
    infos = resolver(host, 443, type=socket.SOCK_STREAM)
    found = set()
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        need(ip.is_global, "PROVIDER_RESOLUTION_NOT_GLOBAL")
        found.add(ip)
    need(bool(found), "PROVIDER_RESOLUTION_EMPTY")
    return [str(ip) for ip in sorted(found, key=str)]


def resolver_addresses(resolv_conf: Path = Path("/etc/resolv.conf")) -> list[str]:
    found = set()
    for line in resolv_conf.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver":
            found.add(str(ipaddress.ip_address(parts[1].split("%")[0])))
    need(bool(found), "RESOLVER_ADDRESSES_UNAVAILABLE")
    return sorted(found, key=str)


def render_egress_dropin(provider_ips: list[str], resolvers: list[str]) -> str:
    """Fail-closed systemd cgroup IP policy: deny any except pinned destination + DNS."""
    clean_provider = sorted({str(ipaddress.ip_address(x)) for x in provider_ips}, key=str)
    clean_resolvers = sorted({str(ipaddress.ip_address(x)) for x in resolvers}, key=str)
    need(bool(clean_provider), "EGRESS_PROVIDER_ADDRESSES_REQUIRED")
    need(bool(clean_resolvers), "EGRESS_RESOLVERS_REQUIRED")
    for value in clean_provider:
        need(ipaddress.ip_address(value).is_global, "EGRESS_PROVIDER_NOT_GLOBAL")
    lines = [
        "# Generated by AI-EXEC-001 v1.9 deploy_live.py. Root-owned; do not hand edit.",
        "# IPAddressDeny=any is also in the base unit. Only the fixed approved provider",
        "# addresses resolved at authorized activation and DNS resolver(s) are allowed.",
        "[Service]",
        "IPAddressDeny=any",
    ]
    lines += ["IPAddressAllow=" + value for value in clean_provider]
    lines += ["IPAddressAllow=" + value for value in clean_resolvers]
    return "\n".join(lines) + "\n"


class Deployment:
    def __init__(self, root="/", runner=None, worker_uid=None, worker_gid=None, consumer_uid=None, consumer_gid=None, resolver=None, resolvers=None, platform_check=False, test_mode=False):
        self.p = Paths(root)
        self.runner = runner or self._run
        self.worker_uid = worker_uid if worker_uid is not None else pwd.getpwnam(WORKER).pw_uid
        self.worker_gid = worker_gid if worker_gid is not None else grp.getgrnam(WORKER).gr_gid
        self.consumer_uid = consumer_uid if consumer_uid is not None else pwd.getpwnam(CONSUMER).pw_uid
        if consumer_gid is not None:
            self.consumer_gid = consumer_gid
        else:
            try:
                self.consumer_gid = grp.getgrnam(CONSUMER).gr_gid
            except KeyError:
                self.consumer_gid = os.getegid()
        self.resolver = resolver or addresses_for_provider
        self.resolvers = (lambda: resolvers) if resolvers is not None else resolver_addresses
        self.platform_check = platform_check
        self.test_mode = test_mode

    def _run(self, args):
        return subprocess.run(args, check=True, timeout=45, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def platform(self) -> None:
        if self.platform_check:
            need(os.geteuid() == 0 and socket.gethostname().split(".")[0] == "bashnation-production-02", "AUTHORITATIVE_PRODUCTION_ROOT_REQUIRED")

    def call(self, args, *, check=True):
        try:
            result = self.runner(args)
        except Exception as exc:
            if check:
                raise DeployError("SYSTEM_COMMAND_FAILED_" + type(exc).__name__) from None
            return None
        if check and getattr(result, "returncode", 0) != 0:
            raise DeployError("SYSTEM_COMMAND_FAILED")
        return result

    def credential_state(self) -> dict:
        try:
            st = self.p.credential.lstat()
        except OSError:
            return {"present": False}
        return {
            "present": True,
            "regular_no_symlink": stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode),
            "root_owned": st.st_uid == 0,
            "mode_0600": stat.S_IMODE(st.st_mode) == 0o600,
            "single_link": st.st_nlink == 1,
            "size_valid": 0 < st.st_size <= 4096,
        }

    def gate_state(self) -> dict:
        try:
            st = self.p.gate.lstat()
        except OSError:
            return {"present": False}
        return {
            "present": True,
            "regular_no_symlink": stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode),
            "root_owned": st.st_uid == 0,
            "root_group": st.st_gid == 0,
            "mode_0644": stat.S_IMODE(st.st_mode) == 0o644,
            "single_link": st.st_nlink == 1,
        }

    def plan(self) -> dict:
        """Read-only plan. Never opens credential source, performs DNS or provider I/O."""
        verify_package()
        targets_absent = all(not (x.exists() or x.is_symlink()) for x in (self.p.app, self.p.state, self.p.live_socket_unit, self.p.live_worker_unit, self.p.egress_dir))
        preview_units = all((x.is_file() and not x.is_symlink()) for x in (self.p.preview_socket_unit, self.p.preview_worker_unit))
        preview_active = self.call(["systemctl", "is-active", PREVIEW_SOCKET], check=False)
        active = preview_active is not None and getattr(preview_active, "returncode", 1) == 0
        credential = self.credential_state()
        credential_ok = credential.get("present") and all(credential.get(k) for k in ("regular_no_symlink", "root_owned", "mode_0600", "single_link", "size_valid"))
        gate = self.gate_state()
        blockers = []
        if not targets_absent:
            blockers.append("LIVE_TARGET_PRESENT_REVIEW_REQUIRED")
        if not preview_units:
            blockers.append("ACCEPTED_PREVIEW_UNITS_UNAVAILABLE")
        if not active:
            blockers.append("ACCEPTED_PREVIEW_NOT_ACTIVE")
        if self.worker_uid == 0 or self.consumer_uid in (0, self.worker_uid):
            blockers.append("ACCOUNT_BOUNDARY_UNSAFE")
        if not credential_ok:
            blockers.append("PROVIDER_CREDENTIAL_NOT_READY")
        if gate.get("present"):
            blockers.append("PAID_EXECUTION_GATE_PRESENT_REVIEW_REQUIRED")
        blockers.append("SEPARATE_ACTIVATION_APPROVAL_REQUIRED_FOR_INSTALL")
        return {
            "status": "READ_ONLY_PLAN_NO_CHANGES",
            "schema": "bnsn-ai-execution-live-deploy-plan-v1.9-rc9",
            "resolved_provider_dns_performed": False,
            "credential_value_read": False,
            "provider_requests": 0,
            "preview_preserve": preview_units,
            "preview_active": active,
            "targets_absent": targets_absent,
            "credential_source": credential,
            "paid_execution_gate": gate,
            "paid_execution_default": "CLOSED",
            "blockers": blockers,
            "approved_parameters": {"workers": 1, "memory_mib": 256, "runtime_seconds": 120, "tasks": 8, "receipt_bytes": 32 * 1024 * 1024, "public_listener": False, "outbound": "fixed provider endpoint addresses plus DNS resolver only; TLS certificate/hostname validation; no redirects"},
            "rollback": "independently executable: deploy_live.py rollback RECEIPT --operator-approved",
        }

    def _install_file(self, src: Path, dst: Path, mode=0o644, uid=0, gid=0) -> str:
        data = src.read_bytes()
        dst.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        fd, tmpname = tempfile.mkstemp(prefix=".live-install-", dir=dst.parent)
        tmp = Path(tmpname)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data); out.flush(); os.fchmod(out.fileno(), mode)
                if os.geteuid() == 0:
                    os.fchown(out.fileno(), uid, gid)
                os.fsync(out.fileno())
            os.link(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)
        return hashlib.sha256(data).hexdigest()

    def _write_root_file(self, dst: Path, text: str, mode=0o644) -> str:
        data = text.encode()
        dst.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        fd, tmpname = tempfile.mkstemp(prefix=".live-install-", dir=dst.parent)
        tmp = Path(tmpname)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data); out.flush(); os.fchmod(out.fileno(), mode); os.fsync(out.fileno())
            os.link(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)
        return hashlib.sha256(data).hexdigest()

    def _owned_match(self, path: Path, expected: str) -> bool:
        try:
            st = path.lstat()
            return stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode) and sha(path) == expected
        except OSError:
            return False

    def backup(self, destination: Path) -> dict:
        """Root-private consistent backup of canonical DB and preview/live receipts."""
        need((self.p.rollback_parent).is_dir(), "ROLLBACK_PARENT_UNAVAILABLE")
        destination.mkdir(mode=0o700)
        canonical = sqlite_backup(self.p.canonical, destination / "clan.before-live.db")
        copied = 0
        for receipts in (self.p.preview_receipts, self.p.state / "receipts"):
            if receipts.is_dir() and not receipts.is_symlink():
                name = "preview-receipts" if receipts == self.p.preview_receipts else "live-receipts"
                target = destination / name
                target.mkdir(mode=0o700)
                for f in sorted(receipts.iterdir()):
                    st = f.lstat()
                    need(stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode), "UNSAFE_RECEIPT_DURING_BACKUP")
                    shutil.copyfile(f, target / f.name)
                    (target / f.name).chmod(0o600)
                    copied += 1
        return {"canonical": canonical, "receipt_files_copied": copied, "receipts_policy": "unresolved receipts retained; never deleted by rollback"}

    def _record(self, directory: Path, receipt: dict) -> None:
        _write_json(directory / "receipt.json", receipt)

    def install(self) -> Path:
        """Future authorized operator only. Main requires explicit activation flag."""
        self.platform()
        plan = self.plan()
        need(plan["targets_absent"] and plan["preview_preserve"] and plan["preview_active"], "INSTALL_PREFLIGHT_FAILED")
        need("PROVIDER_CREDENTIAL_NOT_READY" not in plan["blockers"], "PROVIDER_CREDENTIAL_NOT_READY")
        need("PAID_EXECUTION_GATE_PRESENT_REVIEW_REQUIRED" not in plan["blockers"], "PAID_EXECUTION_GATE_NOT_CLOSED")
        need(os.geteuid() == 0 or self.test_mode, "ROOT_REQUIRED_FOR_INSTALL")
        provider_ips = self.resolver()
        resolvers = self.resolvers()
        egress_text = render_egress_dropin(provider_ips, resolvers)
        directory = Path(tempfile.mkdtemp(prefix="core-ai-live-rollback-", dir=self.p.rollback_parent)); directory.chmod(0o700)
        receipt = {"status": "IN_PROGRESS", "schema": "bnsn-ai-execution-live-install-v1.9-rc9", "started_epoch": int(time.time()), "files": {}, "state_owned_by_worker": False, "preview_disabled": False, "live_started": False, "backup": None}
        self._record(directory, receipt)
        try:
            receipt["backup"] = self.backup(directory / "backup"); self._record(directory, receipt)
            self.p.app.mkdir(mode=0o755); (self.p.app / "reference").mkdir(mode=0o755)
            # Explicit chmod: mkdir(mode) is masked by an operator umask (for
            # example umask 077 from a hardened shell), which would otherwise
            # create the app 0700 so the bashbot worker cannot enter it.
            os.chmod(self.p.app, 0o755); os.chmod(self.p.app / "reference", 0o755)
            sources = {name: ("runtime/" + name if name in RUNTIME_SHA else name) for name in APP_FILES}
            for name, rel in sources.items():
                dst = self.p.app / name
                receipt["files"][str(dst)] = self._install_file(ROOT / rel, dst)
            self._record(directory, receipt)
            self.p.state.mkdir(mode=0o700)
            if os.geteuid() == 0:
                os.chown(self.p.state, self.worker_uid, self.worker_gid)
            receipt["state_owned_by_worker"] = True; self._record(directory, receipt)
            lock = self.p.state / "gateway.lock"
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                if os.geteuid() == 0:
                    os.fchown(fd, self.worker_uid, self.worker_gid)
            finally:
                os.close(fd)
            receipts_dir = self.p.state / "receipts"
            receipts_dir.mkdir(mode=0o700)
            if os.geteuid() == 0:
                os.chown(receipts_dir, self.worker_uid, self.worker_gid)
                os.chown(lock, self.worker_uid, self.worker_gid)
            for name in (LIVE_SOCKET, LIVE_WORKER):
                dst = self.p.unitdir / name
                receipt["files"][str(dst)] = self._install_file(ROOT / "live-units" / name, dst, mode=0o644)
            receipt["egress"] = {"path": str(self.p.egress_file), "sha256": self._write_root_file(self.p.egress_file, egress_text), "provider_ips": list(provider_ips), "resolver_ips": list(resolvers)}
            self._record(directory, receipt)
            self.call(["systemctl", "daemon-reload"])
            # Preserve preview configuration; only stop/disable during future authorized cutover.
            self.call(["systemctl", "disable", "--now", PREVIEW_SOCKET])
            self.call(["systemctl", "stop", "bnsn-ai-execution-website@*.service"], check=False)
            receipt["preview_disabled"] = True; self._record(directory, receipt)
            # Persist the attempt BEFORE systemctl start. A nonzero start exit
            # can still leave a partially started unit/socket; automatic
            # rollback must therefore always stop/disable live in that case.
            receipt["live_started"] = True; self._record(directory, receipt)
            self.call(["systemctl", "start", LIVE_SOCKET])
            self.verify_socket_exclusive()
            self.call(["systemctl", "enable", LIVE_SOCKET])
            receipt["status"] = "LIVE_INSTALLED_PENDING_SEPARATE_PAID_VALIDATION"
            receipt["completed_epoch"] = int(time.time()); self._record(directory, receipt)
            return directory
        except BaseException as exc:
            receipt["install_error"] = safe_code(exc)
            self._record(directory, receipt)
            try:
                self.rollback(directory, receipt)
            except BaseException as rollback_exc:
                receipt["rollback_error"] = safe_code(rollback_exc); self._record(directory, receipt)
            raise

    def verify_socket_exclusive(self) -> None:
        live = self.call(["systemctl", "is-active", LIVE_SOCKET], check=False)
        by = self.call(["systemctl", "is-active", PREVIEW_SOCKET], check=False)
        need(live is not None and getattr(live, "returncode", 1) == 0, "LIVE_SOCKET_NOT_ACTIVE")
        need(not (by is not None and getattr(by, "returncode", 1) == 0), "PREVIEW_SOCKET_STILL_ACTIVE")
        st = self.p.socket.lstat()
        need(stat.S_ISSOCK(st.st_mode) and (st.st_uid, st.st_gid) == (self.consumer_uid, self._consumer_gid()) and stat.S_IMODE(st.st_mode) == 0o600, "SOCKET_EXCLUSIVE_OWNERSHIP_FAILED")
        active = self.call(["systemctl", "list-units", "--state=active,activating,deactivating", "--no-legend", "bnsn-ai-execution-website@*.service"], check=False)
        need(active is None or not (getattr(active, "stdout", "") or "").strip(), "PREVIEW_WORKER_STILL_ACTIVE")

    def _consumer_gid(self) -> int:
        return self.consumer_gid

    def _ensure_gate_parent(self) -> None:
        parent = self.p.gate.parent
        parent.mkdir(parents=True, exist_ok=True)
        # 0711 root: enough for the worker to traverse/read the 0644 gate file,
        # but the unprivileged worker cannot list or modify the directory.
        os.chmod(parent, 0o711)
        if os.geteuid() == 0:
            os.chown(parent, 0, 0)

    def gate_enable(self) -> dict:
        """Root-controlled open only; never automatic. Writes fixed marker."""
        from paid_gate import APPROVAL_MARKER

        self.platform()
        need(os.geteuid() == 0, "ROOT_REQUIRED_FOR_GATE")
        need(self.gate_state() == {"present": False}, "PAID_GATE_ALREADY_PRESENT")
        self._ensure_gate_parent()
        self._write_root_file(self.p.gate, APPROVAL_MARKER, mode=0o644)
        need(self.gate_state().get("regular_no_symlink") and self.gate_state().get("root_owned") and self.gate_state().get("mode_0644"), "PAID_GATE_ENABLE_VERIFY_FAILED")
        return {"status": "PAID_EXECUTION_GATE_OPEN", "gate": str(self.p.gate), "note": "separate bounded spend approval still required before any generate"}

    def gate_disable(self) -> dict:
        """Root-controlled close; removes only the exact regular marker."""
        from paid_gate import APPROVAL_MARKER

        self.platform()
        need(os.geteuid() == 0, "ROOT_REQUIRED_FOR_GATE")
        state = self.gate_state()
        if state == {"present": False}:
            return {"status": "PAID_EXECUTION_GATE_ALREADY_CLOSED"}
        need(state.get("regular_no_symlink") and state.get("root_owned") and state.get("root_group") and state.get("single_link") and state.get("mode_0644"), "PAID_GATE_UNSAFE")
        if self.p.gate.read_text() != APPROVAL_MARKER:
            raise DeployError("PAID_GATE_CONTENT_MISMATCH_MANUAL_REVIEW")
        self.p.gate.unlink()
        return {"status": "PAID_EXECUTION_GATE_CLOSED", "gate": str(self.p.gate)}

    def rollback(self, directory: Path, receipt: dict | None = None, *, explicit: bool = True) -> None:
        """Restore preview; never restore canonical snapshot or delete live receipts."""
        receipt = receipt if receipt is not None else json.loads((directory / "receipt.json").read_text())
        need(explicit is True, "ROLLBACK_EXPLICIT_OPERATOR_APPROVAL_REQUIRED")
        need(directory.parent == self.p.rollback_parent and directory.name.startswith("core-ai-live-rollback-") and not directory.is_symlink(), "INVALID_ROLLBACK_RECEIPT")
        need(directory.lstat().st_uid == os.geteuid() and stat.S_IMODE(directory.lstat().st_mode) == 0o700, "UNSAFE_ROLLBACK_RECEIPT")
        need(receipt.get("schema") == "bnsn-ai-execution-live-install-v1.9-rc9", "ROLLBACK_RECEIPT_SCHEMA_MISMATCH")
        # Only stop live units that this receipt says were started/enabled.
        if receipt.get("live_started"):
            self.call(["systemctl", "disable", "--now", LIVE_SOCKET], check=False)
            self.call(["systemctl", "stop", "bnsn-ai-execution-live@*.service"], check=False)
            active = self.call(["systemctl", "list-units", "--state=active,activating,deactivating", "--no-legend", "bnsn-ai-execution-live@*.service"], check=False)
            need(active is None or not (getattr(active, "stdout", "") or "").strip(), "LIVE_WORKERS_STILL_ACTIVE")
            if self.p.socket.exists() or self.p.socket.is_symlink():
                st = self.p.socket.lstat()
                # Remove only the socket file after live unit stopped; verify not a regular unexpected file.
                need(stat.S_ISSOCK(st.st_mode), "UNEXPECTED_SHARED_SOCKET_FILE")
                self.p.socket.unlink()
        # Restore untouched accepted preview first, preserving its configuration/app/state.
        if receipt.get("preview_disabled"):
            self.call(["systemctl", "daemon-reload"])
            self.call(["systemctl", "enable", "--now", PREVIEW_SOCKET])
        # Remove only exact live files we installed and whose hashes still match.
        for name, expected in list(receipt.get("files", {}).items()):
            p = Path(name)
            if not (p.exists() or p.is_symlink()):
                continue
            need(self._owned_match(p, expected), "CHANGED_LIVE_FILE_MANUAL_REVIEW")
            p.unlink()
        egress = receipt.get("egress") or {}
        if egress:
            p = Path(egress["path"])
            if p.exists() or p.is_symlink():
                need(self._owned_match(p, egress["sha256"]), "CHANGED_EGRESS_POLICY_MANUAL_REVIEW")
                p.unlink()
        for d in (self.p.egress_dir, self.p.app / "reference", self.p.app, self.p.unitdir / "bnsn-ai-execution-live@.service.d"):
            if d.exists():
                need(d.is_dir() and not d.is_symlink(), "UNSAFE_LIVE_DIRECTORY_ROLLBACK")
                with contextlib.suppress(OSError):
                    d.rmdir()  # removes only empty live-owned dirs
        # Retain protected live receipts/state root-private; never delete usage records.
        if self.p.state.exists() and not self.p.state.is_symlink():
            st = self.p.state.lstat()
            need(stat.S_ISDIR(st.st_mode) and st.st_uid == self.worker_uid, "UNEXPECTED_LIVE_STATE_OWNERSHIP")
            target = self.p.state.with_name(self.p.state.name + ".retained-" + directory.name)
            need(not target.exists() and not target.is_symlink(), "RETAINED_STATE_TARGET_EXISTS")
            if os.geteuid() == 0:
                os.chown(self.p.state, 0, 0)
            self.p.state.chmod(0o700)
            os.rename(self.p.state, target)
            receipt["retained_live_state"] = str(target)
            receipt["retained_policy"] = "all live receipts and state retained root-private; canonical DB untouched; no credits restored or usage erased"
        if receipt.get("preview_disabled"):
            self.call(["systemctl", "daemon-reload"])
            active = self.call(["systemctl", "is-active", PREVIEW_SOCKET], check=False)
            need(active is not None and getattr(active, "returncode", 1) == 0, "PREVIEW_RESTORE_NOT_ACTIVE")
        receipt["status"] = "ROLLED_BACK_TO_SYNTHETIC_PREVIEW" if receipt.get("preview_disabled") else "ROLLED_BACK_BEFORE_CUTOVER"
        receipt["rolled_back_epoch"] = int(time.time())
        self._record(directory, receipt)


def _main_guard(argv: list[str]) -> tuple[str, list[str]]:
    if not argv:
        raise DeployError("MODE_REQUIRED")
    return argv[0], argv[1:]


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    dry = sub.add_parser("dry-run")
    inst = sub.add_parser("install")
    inst.add_argument("--activation-approved-live-gateway", action="store_true")
    rb = sub.add_parser("rollback")
    rb.add_argument("receipt", type=Path)
    rb.add_argument("--operator-approved", action="store_true")
    gate = sub.add_parser("gate")
    gate.add_argument("action", choices=("enable", "disable"))
    gate.add_argument("--paid-execution-approved", action="store_true")
    gate.add_argument("--operator-approved", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "dry-run":
            os.umask(0o077)
            deployment = Deployment(platform_check=True)
            deployment.platform()
            print(json.dumps(deployment.plan(), indent=2, sort_keys=True))
            return 0
        if args.mode == "install":
            need(args.activation_approved_live_gateway is True, "ACTIVATION_APPROVAL_FLAG_REQUIRED")
            deployment = Deployment(platform_check=True)
            receipt = deployment.install()
            print("LIVE INSTALLED PENDING SEPARATE PAID VALIDATION — rollback receipt:", receipt)
            return 0
        if args.mode == "gate":
            os.umask(0o077)
            deployment = Deployment(platform_check=True)
            deployment.platform()
            if args.action == "enable":
                need(args.paid_execution_approved is True, "PAID_EXECUTION_APPROVAL_FLAG_REQUIRED")
                print(json.dumps(deployment.gate_enable(), sort_keys=True))
            else:
                need(args.operator_approved is True, "GATE_OPERATOR_APPROVAL_FLAG_REQUIRED")
                print(json.dumps(deployment.gate_disable(), sort_keys=True))
            return 0
        need(args.operator_approved is True, "ROLLBACK_EXPLICIT_OPERATOR_APPROVAL_REQUIRED")
        deployment = Deployment(platform_check=True)
        deployment.rollback(args.receipt, explicit=True)
        print("ROLLBACK COMPLETE TO SYNTHETIC PREVIEW — usage records and live receipts retained")
        return 0
    except Exception as exc:
        print("LIVE DEPLOYMENT FAILED CLOSED: " + safe_code(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
