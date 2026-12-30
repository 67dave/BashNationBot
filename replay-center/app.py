"""BNSN Replay Center: private, standalone Clash of Clans replay intake."""
from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, make_response, redirect,
                   render_template, request, send_file, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
UPLOAD_LIMIT = 1024 * 1024 * 1024
STORAGE_QUOTA = 20 * 1024 * 1024 * 1024
KEEP_FREE = 10 * 1024 * 1024 * 1024  # v0.213: the whole server keeps this much, whatever the quota says
ALLOWED_EXTENSIONS = {"mp4", "mov", "webm", "m4v"}
CLANS = [
    ("Bash Nation", "#YOURCLANTAG", ""),
    ("Mad RaM", "#FAMILYCLAN_2", ""),
    ("The Shadow Gate", "#FAMILYCLAN_4", ""),
    ("I Hawks", "#FAMILYCLAN_3", "Champion League I"),
    ("Other / guest clan", "Other", ""),
]


def env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default)).expanduser().resolve()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("REPLAY_SECRET_KEY") or secrets.token_hex(32),
    DATABASE=str(env_path("REPLAY_DATABASE", str(BASE_DIR / "instance" / "replays.sqlite3"))),
    STORAGE_DIR=str(env_path("REPLAY_STORAGE_DIR", str(BASE_DIR / "private-replays"))),
    MAX_CONTENT_LENGTH=UPLOAD_LIMIT + 2 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") == "1",
    PERMANENT_SESSION_LIFETIME=8 * 60 * 60,
    TEMPLATES_AUTO_RELOAD=False,
)
if os.environ.get("TRUST_PROXY", "1") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
Path(app.config["STORAGE_DIR"]).mkdir(parents=True, exist_ok=True)


@contextmanager
def connect_db():
    conn = sqlite3.connect(app.config["DATABASE"], timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect_db() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS replays (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            public_id TEXT NOT NULL UNIQUE,
            player_name TEXT NOT NULL,
            player_tag TEXT NOT NULL,
            clan_name TEXT NOT NULL,
            clan_tag TEXT NOT NULL,
            replay_title TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            original_filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL UNIQUE,
            mime_type TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            broadcast_permission TEXT NOT NULL CHECK (broadcast_permission IN ('yes','no')),
            permission_confirmed INTEGER NOT NULL CHECK (permission_confirmed = 1),
            status TEXT NOT NULL DEFAULT 'New' CHECK (status IN ('New','Reviewed','Selected for broadcast','Archived')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS upload_limits (
            ip_hash TEXT NOT NULL,
            day TEXT NOT NULL,
            count INTEGER NOT NULL,
            PRIMARY KEY (ip_hash, day)
        );
        CREATE TABLE IF NOT EXISTS replay_scan_choice (
            public_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL CHECK (mode IN ('auto','manual')),
            chosen_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS replay_created_idx ON replays(created_at DESC);
        """)


init_db()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    session.permanent = True  # v0.163: rolling 8-hour session, refreshed on every request
    return token


# ---- v0.212 trusted devices, the scan choice and clearer checks
ADMIN_API = os.environ.get("BNSN_ADMIN_URL", "http://127.0.0.1:8092") + "/bnadmin/api/replay-device"  # the BNSN admin, on this server
ANALYSIS_INDEX = Path(os.environ.get("REPLAY_ANALYSIS", "/var/lib/bnsn-replay-analysis")) / "index.json"
DEVICE_COOKIE = "bnsn_device"


def ask_admin(body: dict):
    """The admin's answer, or None. When the admin can't be reached, a trusted device is treated like any other and uploads still work."""
    try:
        call = urllib.request.Request(ADMIN_API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Host": "bnsn.online"})
        with urllib.request.urlopen(call, timeout=3) as reply:
            data = json.loads(reply.read(10_000))
        return data if isinstance(data, dict) and data.get("name") else None
    except (OSError, ValueError):
        return None


def trusted_device():
    if "device" not in g:
        token = request.cookies.get(DEVICE_COOKIE, "")
        g.device = ask_admin({"token": token}) if 20 <= len(token) <= 200 else None
    return g.device


def scan_choice_ready() -> bool:
    """True once the analyzer is on and goes by this choice. It says so in its index.json."""
    try:
        return json.loads(ANALYSIS_INDEX.read_text(encoding="utf-8")).get("scan_choice") is True
    except (OSError, ValueError, AttributeError):
        return False


def clean_player_tag(value: str) -> str:
    """The tag with its #, or nothing when it isn't a tag. Tags have no letter O, so an O is a zero."""
    value = re.sub(r"\s+", "", value).upper()
    if re.fullmatch(r"#[0-9A-Z]{3,15}", value):
        return value.replace("O", "0")
    if re.fullmatch(r"[0289PYLQGRJCUVO]{6,12}", value) and re.search(r"[0-9]", value):
        return "#" + value.replace("O", "0")
    return ""


@app.get("/trust")
def trust_device():
    """The BNSN admin's "Trust this device" ends here with a one-time ticket."""
    ticket = request.args.get("ticket", "")
    device = ask_admin({"ticket": ticket}) if 20 <= len(ticket) <= 200 else None
    response = redirect(url_for("index"))
    response.headers["Cache-Control"] = "no-store"
    if device and device.get("token"):
        flash("This device is now trusted for replays.", "success")
        response.set_cookie(DEVICE_COOKIE, device["token"], max_age=400 * 86400, secure=app.config["SESSION_COOKIE_SECURE"], httponly=True, samesite="Lax")
    else:
        flash("That link has expired. In the BNSN admin, open Replays and press Trust this device again.", "error")
    return response


def no_room(db, size: int) -> str | None:
    """Why a video of this size can't be taken, or None."""
    if used_storage(db) + size > STORAGE_QUOTA:
        return "The replay storage doesn’t have room for this video. Please contact a BNSN admin."
    if shutil.disk_usage(app.config["STORAGE_DIR"]).free - size < KEEP_FREE:
        return "The server is low on space, so uploads are paused. Please contact a BNSN admin."
    return None


@app.get("/upload/check")
def upload_check():
    """Asked before a video is sent, so nobody uploads for minutes just to be refused."""
    size = request.args.get("bytes", 0, type=int) or 0
    day = datetime.now(timezone.utc).date().isoformat()
    with connect_db() as db:
        row = db.execute("SELECT count FROM upload_limits WHERE ip_hash=? AND day=?", (upload_ip_hash(), day)).fetchone()
        full = no_room(db, max(0, size))
    message = "Upload limit reached for today. Try again tomorrow or contact a BNSN admin." if row and row["count"] >= 10 else full
    response = jsonify(ok=message is None, message=message)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.context_processor
def inject_template_values():
    return {"csrf_token": csrf_token, "clans": CLANS, "trusted_device": trusted_device, "scan_choice_ready": scan_choice_ready}


@app.before_request
def csrf_protect():
    if request.method == "POST" and request.endpoint != "app_upload":  # an app has no form or cookie; its one-time pass is checked there
        expected = session.get("csrf_token", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(ok=False, code="form_expired", message="This page was open for a long time. Refreshing it and trying again."), 400
            abort(400, "Your form expired. Reload the page and try again.")


@app.get("/upload/token")
def upload_token():
    """v0.163: fresh form token for a page that has been open a while (same-origin fetch, never cached)."""
    response = jsonify(ok=True, csrf_token=csrf_token())
    response.headers["Cache-Control"] = "no-store"
    return response


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def is_xhr_request() -> bool:
    return request.headers.get("X-Requested-With", "").lower() == "xmlhttprequest"


def upload_ip_hash() -> str:
    secret = app.config["SECRET_KEY"].encode()
    return hmac.new(secret, request.remote_addr.encode(), hashlib.sha256).hexdigest()


def take_rate_limit() -> bool:
    day = datetime.now(timezone.utc).date().isoformat()
    with connect_db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM upload_limits WHERE day < date('now', '-30 day')")
        row = db.execute("SELECT count FROM upload_limits WHERE ip_hash=? AND day=?", (upload_ip_hash(), day)).fetchone()
        if row and row["count"] >= 10:
            db.rollback()
            return False
        db.execute("""INSERT INTO upload_limits(ip_hash,day,count) VALUES(?,?,1)
                     ON CONFLICT(ip_hash,day) DO UPDATE SET count=count+1""", (upload_ip_hash(), day))
    return True


def used_storage(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT COALESCE(SUM(file_size),0) AS total FROM replays").fetchone()
    return int(row["total"])


@app.get("/")
def index():
    with connect_db() as db:
        used = used_storage(db)
    return render_template("index.html", used=used, quota=STORAGE_QUOTA, max_file=UPLOAD_LIMIT)


# ---- v0.237 uploads from the apps and chats: the BNSN admin gives a pass for one replay, the video itself comes here as the whole body
def ask_pass(ticket: str) -> tuple[dict | None, bool]:
    """(what the pass is for or None, whether the admin answered)."""
    if not 20 <= len(ticket) <= 200:
        return None, True
    try:
        call = urllib.request.Request(ADMIN_API, data=json.dumps({"upload": ticket}).encode(), headers={"Content-Type": "application/json", "Host": "bnsn.online"})
        with urllib.request.urlopen(call, timeout=5) as reply:
            data = json.loads(reply.read(20_000))
        return (data, True) if isinstance(data, dict) and re.fullmatch(r"[0-9a-f]{16}", str(data.get("public_id"))) else (None, False)
    except urllib.error.HTTPError as exc:
        return None, exc.code == 401
    except (OSError, ValueError):
        return None, False


def app_answer(http: int, code: str, message: str, **more):
    response = jsonify(ok=http < 300, code=code, message=message, **more)
    response.headers["Cache-Control"] = "no-store"
    if http == 503:
        response.headers["Retry-After"] = "30"
    return response, http


@app.route("/upload/app", methods=["POST", "PUT"])
def app_upload():
    what, answered = ask_pass(request.headers.get("X-Upload-Ticket", ""))
    if not answered:
        return app_answer(503, "try_later", "BNSN is busy right now. Send the same upload again in a minute.")
    if not what:
        return app_answer(401, "bad_pass", "This upload pass isn’t valid any more. Ask bnsn.online for a new one.")
    public_id, size = what["public_id"], request.content_length
    have = lambda db: db.execute("SELECT 1 FROM replays WHERE public_id=?", (public_id,)).fetchone()
    with connect_db() as db:
        if have(db):
            return app_answer(200, "already", "BNSN already has this replay.", id=public_id)
        if not size or size > UPLOAD_LIMIT:
            return app_answer(411 if size is None else 413, "size", "The video must be between 1 byte and 1 GB, and the request must say its length.")
        if what.get("bytes") and what["bytes"] != size:
            return app_answer(400, "wrong_size", "This isn’t the size that was announced. Send the video file itself as the body, not a form.")
        full = no_room(db, size)
    if full:
        return app_answer(507, "full", full)
    end = str(what.get("ending", "")).lower()
    if end not in ALLOWED_EXTENSIONS:
        return app_answer(400, "kind", "Use an MP4, MOV, WebM, or M4V video.")
    stored_name = f"{uuid.uuid4().hex}.{end}"
    target, digest, got, start = Path(app.config["STORAGE_DIR"]) / stored_name, hashlib.sha256(), 0, b""
    kept = False
    try:
        with target.open("xb") as out:
            while got < size:
                chunk = request.stream.read(min(1024 * 1024, size - got))
                if not chunk:
                    break
                start = start or chunk[:12]
                digest.update(chunk)
                out.write(chunk)
                got += len(chunk)
        if got != size:
            return app_answer(400, "cut_off", "The upload stopped early. Send it again with the same pass.")
        if not (start.startswith(b"\x1a\x45\xdf\xa3") if end == "webm" else start[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")):
            return app_answer(400, "not_video", "This isn’t a video file. Send the video file itself as the body, not a form.")
        if what.get("sha256") and what["sha256"] != digest.hexdigest():
            return app_answer(400, "damaged", "The video arrived damaged. Send it again with the same pass.")
        with connect_db() as db:
            db.execute("BEGIN IMMEDIATE")
            if have(db):
                return app_answer(200, "already", "BNSN already has this replay.", id=public_id)
            full = no_room(db, 0) if used_storage(db) + size <= STORAGE_QUOTA else no_room(db, size)  # the file is on the disk already
            if full:
                return app_answer(507, "full", full)
            text = lambda key, most: str(what.get(key) or "")[:most]
            db.execute("""INSERT INTO replays(public_id,player_name,player_tag,clan_name,clan_tag,
                          replay_title,notes,original_filename,stored_filename,mime_type,file_size,
                          broadcast_permission,permission_confirmed,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
                       (public_id, text("player_name", 80), clean_player_tag(text("player_tag", 80)), text("clan_name", 80), text("clan_tag", 20), text("title", 100),
                        text("notes", 1000), secure_filename(text("file_name", 180)) or stored_name, stored_name, mimetypes.guess_type(stored_name)[0] or "video/mp4",
                        size, "yes" if what.get("broadcast_permission") is True else "no", utc_now()))
            scan_mode = "auto" if what.get("analyze") is True and scan_choice_ready() else "manual"
            db.execute("INSERT INTO replay_scan_choice(public_id,mode,chosen_at) VALUES(?,?,?)", (public_id, scan_mode, utc_now()))
        kept = True
    finally:
        if not kept:
            target.unlink(missing_ok=True)
    return app_answer(201, "received", "Replay received.", id=public_id, status="New", scan=scan_mode, bytes=size)


def render_upload_form(status: int):
    with connect_db() as db:
        used = used_storage(db)
    return render_template("index.html", used=used, quota=STORAGE_QUOTA, max_file=UPLOAD_LIMIT), status


@app.post("/upload")
def upload():
    player_name = request.form.get("player_name", "").strip()[:80]
    typed_tag = request.form.get("player_tag", "").strip()[:80]
    player_tag = clean_player_tag(typed_tag)
    clan_tag = request.form.get("clan_tag", "").strip()
    clan = next(((name, tag) for name, tag, _league in CLANS if tag == clan_tag), None)
    title = request.form.get("replay_title", "").strip()[:100]
    notes = request.form.get("notes", "").strip()[:1000]
    broadcast_permission = request.form.get("broadcast_permission", "")
    permission_confirmed = request.form.get("permission_confirmed") == "yes"
    file = request.files.get("replay_file")
    errors = []
    if not player_name:
        errors.append("Enter the player's in-game name.")
    if not clan:
        errors.append("Choose a clan from the list.")
    if not title:
        errors.append("Add a short replay title.")
    if broadcast_permission not in {"yes", "no"}:
        errors.append("Choose whether BNSN may use this replay in a community broadcast.")
    if not permission_confirmed:
        errors.append("Confirm that you have permission to submit this replay.")
    if not file or not file.filename:
        errors.append("Choose a video file to upload.")
    elif not allowed_file(file.filename):
        errors.append("Use an MP4, MOV, WebM, or M4V video.")
    if errors:
        if is_xhr_request():
            return jsonify(ok=False, message=" ".join(errors)), 400
        for error in errors:
            flash(error, "error")
        return redirect(url_for("index"))
    if not take_rate_limit():
        if is_xhr_request():
            return jsonify(ok=False, message="Upload limit reached for today. Try again tomorrow or contact a BNSN admin."), 429
        flash("Upload limit reached for today. Try again tomorrow or contact a BNSN admin.", "error")
        return render_upload_form(429)

    # Werkzeug spools request bodies to disk; inspect the actual file size before saving.
    file.stream.seek(0, os.SEEK_END)
    file_size = file.stream.tell()
    file.stream.seek(0)
    if file_size <= 0 or file_size > UPLOAD_LIMIT:
        if is_xhr_request():
            return jsonify(ok=False, message="The video must be between 1 byte and 1 GB."), 413
        flash("The video must be between 1 byte and 1 GB.", "error")
        return render_upload_form(413)

    # asked before the database is locked; only a trusted device can choose, anyone else's replay waits for an admin
    scan_mode = "auto" if request.form.get("scan_auto") == "yes" and scan_choice_ready() and trusted_device() else "manual"
    public_id = uuid.uuid4().hex[:16]
    stored_name = f"{uuid.uuid4().hex}.{secure_filename(file.filename).rsplit('.', 1)[1].lower()}"
    storage_dir = Path(app.config["STORAGE_DIR"])
    target = storage_dir / stored_name
    with connect_db() as db:
        db.execute("BEGIN IMMEDIATE")
        full = no_room(db, file_size)
        if full:
            db.rollback()
            if is_xhr_request():
                return jsonify(ok=False, message=full), 507
            flash(full, "error")
            return render_upload_form(507)
        try:
            with target.open("xb") as out:
                while True:
                    chunk = file.stream.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            db.execute("""INSERT INTO replays(public_id,player_name,player_tag,clan_name,clan_tag,
                          replay_title,notes,original_filename,stored_filename,mime_type,file_size,
                          broadcast_permission,permission_confirmed,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
                       (public_id, player_name, player_tag, clan[0], clan[1], title,
                        notes, secure_filename(file.filename)[:180], stored_name,
                        mimetypes.guess_type(file.filename)[0] or "application/octet-stream",
                        file_size, broadcast_permission, utc_now()))
            db.execute("INSERT INTO replay_scan_choice(public_id,mode,chosen_at) VALUES(?,?,?)", (public_id, scan_mode, utc_now()))
        except Exception:
            target.unlink(missing_ok=True)
            raise
    note = " The player tag was left out because it didn’t look like a tag." if typed_tag and not player_tag else ""
    if is_xhr_request():
        return jsonify(ok=True, message="Replay received. It is stored privately for the BNSN team to review.", note=note.strip() or None), 201
    flash("Replay received. It is stored privately for the BNSN team to review." + note, "success")
    return redirect(url_for("index"))


@app.get("/admin/login")
def admin_login():
    return render_template("login.html")


@app.post("/admin/login")
def admin_login_post():
    password = os.environ.get("REPLAY_ADMIN_PASSWORD", "")
    supplied = request.form.get("password", "")
    if not password:
        flash("Admin access has not been configured on this server.", "error")
    elif hmac.compare_digest(supplied.encode(), password.encode()):
        session.clear()
        session["is_admin"] = True
        session["csrf_token"] = secrets.token_urlsafe(32)
        session.permanent = True
        return redirect(url_for("admin_dashboard"))
    else:
        flash("That password did not match.", "error")
    return redirect(url_for("admin_login"))


@app.post("/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    return redirect(url_for("index"))


@app.get("/admin")
@admin_required
def admin_dashboard():
    status_filter = request.args.get("status", "")
    allowed_statuses = {"New", "Reviewed", "Selected for broadcast", "Archived"}
    with connect_db() as db:
        if status_filter in allowed_statuses:
            replays = db.execute("SELECT * FROM replays WHERE status=? ORDER BY created_at DESC", (status_filter,)).fetchall()
        else:
            replays = db.execute("SELECT * FROM replays ORDER BY created_at DESC").fetchall()
        used = used_storage(db)
    return render_template("admin.html", replays=replays, used=used, quota=STORAGE_QUOTA,
                           status_filter=status_filter, statuses=sorted(allowed_statuses))


@app.post("/admin/replays/<int:replay_id>/status")
@admin_required
def update_status(replay_id: int):
    status = request.form.get("status", "")
    if status not in {"New", "Reviewed", "Selected for broadcast", "Archived"}:
        abort(400)
    with connect_db() as db:
        cur = db.execute("UPDATE replays SET status=? WHERE id=?", (status, replay_id))
        if cur.rowcount == 0:
            abort(404)
    flash("Replay status updated.", "success")
    return redirect(url_for("admin_dashboard"))


def find_replay(replay_id: int) -> sqlite3.Row:
    with connect_db() as db:
        row = db.execute("SELECT * FROM replays WHERE id=?", (replay_id,)).fetchone()
    if not row:
        abort(404)
    path = Path(app.config["STORAGE_DIR"]) / row["stored_filename"]
    if not path.is_file():
        abort(404)
    return row


def private_file_response(row: sqlite3.Row, attachment: bool):
    filename = row["stored_filename"]
    download_name = row["original_filename"] if attachment else None
    if os.environ.get("USE_X_ACCEL_REDIRECT", "0") == "1":
        response = make_response("", 200)
        response.headers["X-Accel-Redirect"] = f"/_private_replays/{filename}"
        response.headers["Content-Type"] = row["mime_type"]
        response.headers["Content-Length"] = str(row["file_size"])
        response.headers["Content-Disposition"] = ("attachment" if attachment else "inline") + (f'; filename="{download_name}"' if download_name else "")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    return send_file(Path(app.config["STORAGE_DIR"]) / filename, mimetype=row["mime_type"],
                     as_attachment=attachment, download_name=download_name,
                     conditional=True, max_age=0)


@app.get("/admin/replays/<int:replay_id>/video")
@admin_required
def replay_video(replay_id: int):
    return private_file_response(find_replay(replay_id), False)


@app.get("/admin/replays/<int:replay_id>/download")
@admin_required
def replay_download(replay_id: int):
    return private_file_response(find_replay(replay_id), True)


@app.post("/admin/replays/<int:replay_id>/delete")
@admin_required
def delete_replay(replay_id: int):
    with connect_db() as db:
        row = db.execute("SELECT stored_filename FROM replays WHERE id=?", (replay_id,)).fetchone()
        if not row:
            abort(404)
        db.execute("DELETE FROM replays WHERE id=?", (replay_id,))
    (Path(app.config["STORAGE_DIR"]) / row["stored_filename"]).unlink(missing_ok=True)
    flash("Replay and private video file deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.errorhandler(413)
def too_large(_error):
    if is_xhr_request():
        return jsonify(ok=False, message="That upload is larger than the 1 GB limit."), 413
    flash("That upload is larger than the 1 GB limit.", "error")
    return render_upload_form(413)


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
    return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
