#!/usr/bin/env python3
"""AI-EXEC-001 v1.9 RC7 authorized conditional live-gateway worker.

This additive entry point would let the already accepted Core execution,
accounting, receipt and HTTPS transport code serve authorized Website AI jobs
against the canonical Core ledger. It is design-approved candidate source for
isolated fake-transport testing only. No installer is included. Running
--live without the separately approved systemd credential/worker environment
and canonical Core module pins fails closed before provider use.

Nothing here is imported by the installed v1.6 synthetic preview. The
candidate must not be copied into an approval-granted service without the
separate Infrastructure and operator decision.
"""
from __future__ import annotations

import hashlib
import os
import pwd
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    # ExecStart uses python -I (implies -P), which does not prepend the script
    # directory. Add it explicitly so installed runtime modules are importable.
    sys.path.insert(0, str(ROOT))
CORE_DIR = Path("/opt/bash-nation-bot")
LIVE_STATE = Path("/var/lib/bnsn-ai-execution")
CANONICAL_DB = CORE_DIR / "data" / "clan.db"
CONSUMER = "bnsn-website-ai"
WORKER = "bashbot"

# Exact live accounting baseline acknowledged by the December 19 v1.1-v1.6
# lineage. A changed authoritative Core accounting file fails closed.
CORE_FILE_SHA = {
    "ai_commentary.py": "413c229178dd4dfc41e7a2639435cb9599f427a55d96e56029b54a176f1f6962",
    "ai_global_settings.py": "6a779f549b4f9de6d01f88e8321a6fd895ae7c5a6e05fdde9cfd320e66d7a02c",
    "ai_model_config.py": "6a6e0545d58990c58742d3b4332a60c8f7f0969c8337314ee08c5508106f4f5f",
}
# Closed editorial-voice helper already shipped in accepted v1.6 under
# reference/. A future live app bundles that exact accepted source alongside
# the runtime modules; it is not an installed Core accounting module.
EDITORIAL_SHA = "a2499b1df17890d5a068a83cb9cf980d67f432074e7f61ade38953655555ceae"
EDITORIAL_RELATIVE = Path("reference") / "editorial_v0113.py"
MAX_CREDENTIAL_BYTES = 4096


class LiveError(RuntimeError):
    """Fixed safe reason only; never include credential or provider content."""


def need(ok: object, code: str) -> None:
    if not ok:
        raise LiveError(code)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_core_sources(core_dir: Path = CORE_DIR) -> dict[str, str]:
    """Require exact regular authoritative modules before importing any."""
    verified: dict[str, str] = {}
    for name, expected in CORE_FILE_SHA.items():
        path = core_dir / name
        try:
            info = path.lstat()
        except OSError:
            raise LiveError("CORE_SOURCE_UNAVAILABLE") from None
        need(stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode), "CORE_SOURCE_UNSAFE")
        need(info.st_nlink == 1 and info.st_size <= 2 * 1024 * 1024, "CORE_SOURCE_UNSAFE")
        try:
            actual = sha256_file(path)
        except OSError:
            raise LiveError("CORE_SOURCE_UNAVAILABLE") from None
        need(actual == expected, "CORE_SOURCE_CHANGED")
        verified[name] = actual
    return verified


def verify_editorial_source(app_root: Path = ROOT) -> str:
    """Require the exact accepted bundled editorial helper in the worker app."""
    path = app_root / EDITORIAL_RELATIVE
    try:
        info = path.lstat()
    except OSError:
        raise LiveError("EDITORIAL_SOURCE_UNAVAILABLE") from None
    need(stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode), "EDITORIAL_SOURCE_UNSAFE")
    need(info.st_nlink == 1 and info.st_size <= 2 * 1024 * 1024, "EDITORIAL_SOURCE_UNSAFE")
    try:
        actual = sha256_file(path)
    except OSError:
        raise LiveError("EDITORIAL_SOURCE_UNAVAILABLE") from None
    need(actual == EDITORIAL_SHA, "EDITORIAL_SOURCE_CHANGED")
    return actual


def load_provider_key(credential_dir: str | os.PathLike[str] | None) -> str:
    """Read only the systemd-provisioned provider credential into memory.

    No value, length, prefix or path is returned in errors/logs. Source regular
    file checks and no-follow open prevent credential symlink substitution.
    The credential is never put in receipts or request facts by the gateway.
    """
    need(isinstance(credential_dir, (str, os.PathLike)) and str(credential_dir), "PROVIDER_CREDENTIAL_UNAVAILABLE")
    path = Path(credential_dir) / "provider-key"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise LiveError("PROVIDER_CREDENTIAL_UNAVAILABLE") from None
    try:
        info = os.fstat(fd)
        need(stat.S_ISREG(info.st_mode), "PROVIDER_CREDENTIAL_UNSAFE")
        need(info.st_nlink == 1, "PROVIDER_CREDENTIAL_UNSAFE")
        need(info.st_uid in (0, os.geteuid()), "PROVIDER_CREDENTIAL_UNSAFE")
        need(0 < info.st_size <= MAX_CREDENTIAL_BYTES, "PROVIDER_CREDENTIAL_UNSAFE")
        raw = os.read(fd, MAX_CREDENTIAL_BYTES + 1)
    except OSError:
        raise LiveError("PROVIDER_CREDENTIAL_UNAVAILABLE") from None
    finally:
        os.close(fd)
    need(0 < len(raw) <= MAX_CREDENTIAL_BYTES, "PROVIDER_CREDENTIAL_UNSAFE")
    try:
        value = raw.decode("ascii")
    except UnicodeError:
        raise LiveError("PROVIDER_CREDENTIAL_INVALID") from None
    value = value.rstrip("\r\n")
    need(bool(value) and len(value) <= MAX_CREDENTIAL_BYTES, "PROVIDER_CREDENTIAL_INVALID")
    # The accepted transport independently validates this allow-list too.
    need(all(33 <= ord(char) <= 126 for char in value), "PROVIDER_CREDENTIAL_INVALID")
    return value


def select_model(models, requested_model: str | None = None) -> str:
    """Select the existing configured model without touching process environment."""
    model = requested_model or models.DEFAULT_MODEL
    try:
        supported = bool(models.supported(model))
    except Exception:
        supported = False
    need(supported, "MODEL_UNAVAILABLE")
    return model


class CredentializedAccounting:
    """Read-only accounting adapter that supplies the provider key in memory.

    The accepted v1.6 Service asks its accounting module for settings(). This
    wrapper delegates every operation to the hash-verified authoritative Core
    module, except settings() overlays the systemd-delivered credential and the
    selected existing model directly in memory. It never writes the credential
    to os.environ, a file, argv, logs, facts or receipts. Enablement, shared
    budget, daily limit and revision still come from canonical settings.
    """

    def __init__(self, core, key: str, model: str):
        need(type(key) is str and bool(key) and len(key) <= MAX_CREDENTIAL_BYTES, "PROVIDER_CREDENTIAL_INVALID")
        need(type(model) is str and bool(model), "MODEL_UNAVAILABLE")
        object.__setattr__(self, "_core", core)
        object.__setattr__(self, "_credential", key)
        object.__setattr__(self, "_selected_model", model)

    def __getattr__(self, name):
        if name in {"_credential", "_selected_model"}:
            raise AttributeError(name)
        return getattr(object.__getattribute__(self, "_core"), name)

    def settings(self) -> dict:
        core = object.__getattribute__(self, "_core")
        config = dict(core.settings())
        # Overlay rather than mutate the module's returned dictionary; never
        # inspect ambient key contents. The process environment remains clean.
        config["key"] = object.__getattribute__(self, "_credential")
        config["model"] = object.__getattribute__(self, "_selected_model")
        return config

    def __repr__(self) -> str:
        return "CredentializedAccounting(<redacted>)"


def require_state(state: Path) -> Path:
    """Require worker-private existing state and pre-created execution lock."""
    try:
        info = state.lstat()
    except OSError:
        raise LiveError("LIVE_STATE_UNAVAILABLE") from None
    need(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode), "LIVE_STATE_UNSAFE")
    need(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700, "LIVE_STATE_UNSAFE")
    lock = state / "gateway.lock"
    try:
        sinfo = lock.lstat()
    except OSError:
        raise LiveError("LIVE_LOCK_UNAVAILABLE") from None
    need(stat.S_ISREG(sinfo.st_mode) and not stat.S_ISLNK(sinfo.st_mode), "LIVE_LOCK_UNSAFE")
    need(sinfo.st_uid == os.geteuid() and stat.S_IMODE(sinfo.st_mode) == 0o600 and sinfo.st_nlink == 1, "LIVE_LOCK_UNSAFE")
    receipts = state / "receipts"
    if receipts.exists() or receipts.is_symlink():
        rinfo = receipts.lstat()
        need(stat.S_ISDIR(rinfo.st_mode) and not stat.S_ISLNK(rinfo.st_mode), "LIVE_RECEIPTS_UNSAFE")
        need(rinfo.st_uid == os.geteuid() and stat.S_IMODE(rinfo.st_mode) == 0o700, "LIVE_RECEIPTS_UNSAFE")
    return state


def build_service(state: Path, ai, models, transport, *, expected_db: Path | None = None):
    """Bind accepted v1.6 parity/accounting code to approved real dependencies.

    `ai` and `models` are the hash-verified authoritative Core modules in the
    real worker; tests inject the unchanged reference copies from the accepted
    v1.6 fixture. `transport` must be explicitly supplied: there is no default
    provider/network connection in this constructor.
    """
    require_state(state)
    need(callable(transport), "TRANSPORT_REQUIRED")
    if expected_db is not None:
        try:
            actual = Path(ai.DB_PATH).resolve(strict=True)
            wanted = Path(expected_db).resolve(strict=True)
        except (OSError, AttributeError):
            raise LiveError("CANONICAL_DB_UNAVAILABLE") from None
        need(actual == wanted, "CANONICAL_DB_MISMATCH")
    from parity import Service  # accepted v1.6 runtime module installed alongside this file in a future approved live app
    return Service(ai, models, None, state / "gateway.lock", state / "receipts", transport=transport)


def load_core_modules(core_dir: Path = CORE_DIR):
    """Verify exact live source pins, then import the authoritative modules."""
    verify_core_sources(core_dir)
    verify_editorial_source(ROOT)
    for path in (ROOT / "reference", core_dir):
        directory = str(path.resolve())
        if directory not in sys.path:
            sys.path.insert(0, directory)
    import importlib

    try:
        ai = importlib.import_module("ai_commentary")
        gs = importlib.import_module("ai_global_settings")
        models = importlib.import_module("ai_model_config")
    except Exception:
        raise LiveError("CORE_IMPORT_FAILED") from None
    for module in (ai, gs, models):
        try:
            inside = Path(module.__file__).resolve().parent == Path(directory)
        except (OSError, TypeError):
            inside = False
        need(inside, "CORE_IMPORT_MISMATCH")
    return ai, gs, models


def peer_uid(conn) -> int:
    import socket
    import struct

    return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def serve(conn, state: Path, ai, models, transport, consumer_uid: int) -> None:
    """Authenticate before credential/accounting work, then use accepted broker."""
    import broker as b

    if peer_uid(conn) != consumer_uid:
        conn.settimeout(2)
        try:
            conn.sendall(b.encode(b.error("UNAUTHORIZED")).encode() + b"\n")
        except OSError:
            pass
        return
    service = build_service(state, ai, models, transport)
    b.handle(conn, service, consumer_uid)


def main(argv: list[str] | None = None) -> int:
    """Systemd stdio entry. In operational use requires exact flag --live."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args != ["--live"]:
        print("LIVE GATEWAY REQUIRES EXPLICIT --live", file=sys.stderr)
        return 78
    try:
        import socket

        worker = pwd.getpwnam(WORKER)
        need(os.geteuid() == worker.pw_uid and worker.pw_uid != 0, "LIVE_WORKER_IDENTITY_REQUIRED")
        consumer = pwd.getpwnam(CONSUMER)
        need(consumer.pw_uid != 0 and consumer.pw_uid != worker.pw_uid, "LIVE_CONSUMER_IDENTITY_UNSAFE")
        with socket.socket(fileno=0) as conn:
            # Authenticate the peer before importing accounting modules, opening
            # canonical storage, reading credentials or interpreting any frame.
            import broker as b

            if peer_uid(conn) != consumer.pw_uid:
                conn.settimeout(2)
                try:
                    conn.sendall(b.encode(b.error("UNAUTHORIZED")).encode() + b"\n")
                except OSError:
                    pass
                return 0
            credential_dir = os.environ.get("CREDENTIALS_DIRECTORY")
            need(bool(credential_dir), "LIVE_CREDENTIAL_DIRECTORY_REQUIRED")
            need("OPENAI_API_KEY" not in os.environ, "AMBIENT_PROVIDER_KEY_FORBIDDEN")
            ai, gs, models = load_core_modules(CORE_DIR)
            model = select_model(models)
            key = load_provider_key(credential_dir)
            accounting = CredentializedAccounting(ai, key, model)
            need(Path(accounting.DB_PATH).resolve() == CANONICAL_DB.resolve(), "CANONICAL_DB_MISMATCH")
            from transport import Transport

            transport = Transport(allow_network=True)
            service = build_service(LIVE_STATE, accounting, models, transport, expected_db=CANONICAL_DB)
            from paid_gate import GatedService, PaidExecutionGate

            # Fail-closed paid-execution gate: reconcile stays available, but no
            # generate may reach the transport until a root-controlled approval
            # file is present. Closed by default; deploy_live gate enable/disable.
            service = GatedService(service, PaidExecutionGate(require_root_owner=True))
            b.handle(conn, service, consumer.pw_uid)
        return 0
    except Exception as exc:
        # Fixed safe diagnostics only. Never print exception messages from
        # modules that might contain request, DB or credential-adjacent data.
        code = str(exc) if isinstance(exc, LiveError) else type(exc).__name__
        print("LIVE GATEWAY FAILED CLOSED: " + code[:80], file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
