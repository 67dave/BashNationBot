# BNSN Replay Center

A standalone, mobile-friendly Clash of Clans video intake and private review site. It does not connect to Discord or the BashNation bot. It uses Flask, SQLite, Gunicorn, and Nginx; the server owns the data and media files.

## What it does

- Accepts MP4, MOV, WebM, and M4V videos up to 1 GiB each.
- Collects player name, optional player tag, clan, replay title, notes, and an explicit yes/no broadcast permission choice. Clan options include Bash Nation, Mad RaM, The Shadow Gate, and I Hawks (`#FAMILYCLAN_3`, Champion League I).
- Requires the submitter to confirm they have permission to submit the video, including identifiable voices/players.
- Keeps video files outside the public web root. Only signed-in admins can preview, download, update review status, or delete a replay. The review desk uses one column of replay cards, with submission details above each preview and its controls.
- Shows upload progress and a separate success screen; after a confirmed upload, the form is hidden and submitters can choose “Submit another replay.” It advises submitters to keep the page open while larger videos upload.
- Gives submitters quick recording tips: landscape at 1×, full base and attack visible, context in notes, game audio if possible, and base-owner approval for public defense clips.
- Keeps a 10 GiB quota for accepted replay files, tracked transactionally in SQLite. New uploads are rejected when they would exceed it. The upload form displays current use.
- Uses an admin password from the root-owned environment file, CSRF tokens, secure session cookies over HTTPS, basic per-IP upload throttling, and security headers.
- Uses Nginx internal file delivery for private video previews/downloads, including range requests, so large videos do not consume Python worker memory.

Statuses are for internal review only. “Selected for broadcast” does not publish a video or create a public URL. Any future broadcast workflow should remain a separate, deliberate action.

## Ubuntu DigitalOcean deployment

This uses your existing Ubuntu DigitalOcean server and domain, so it does not add a hosting plan. The app has a hard 10 GiB replay quota; it does not repartition the server disk. With 21 GB available, this leaves about 11 GB for the operating system, your existing site/bot, backups, and temporary upload buffering. Keep an eye on `df -h` because Nginx temporarily buffers incoming videos before the app accepts them. Avoid keeping large backups on the same disk without checking free space.

Assumptions: Ubuntu 22.04/24.04 and Nginx are used. This deployment uses `replays.bnsn.online` at `YOUR_SERVER_IP`; the previous host `replay.bashnationclan.com` redirects to it. Keep this app separate from the bot's Python environment and systemd service.

### 1. Install packages and create service/storage paths

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx acl
sudo adduser --system --group --home /opt/bnsn-replay-center bnsn-replay
sudo mkdir -p /opt/bnsn-replay-center /var/lib/bnsn-replay-center/replays /var/lib/bnsn-replay-center/nginx-tmp
sudo chown -R bnsn-replay:bnsn-replay /opt/bnsn-replay-center /var/lib/bnsn-replay-center
sudo chown -R www-data:www-data /var/lib/bnsn-replay-center/nginx-tmp
sudo chmod 750 /var/lib/bnsn-replay-center /var/lib/bnsn-replay-center/replays
sudo setfacl -m u:www-data:--x /var/lib/bnsn-replay-center
sudo setfacl -m u:www-data:rx -d -m u:www-data:r-x /var/lib/bnsn-replay-center/replays
```

The ACL lets Nginx read accepted video files for authenticated internal delivery while the Nginx worker cannot modify them or read the SQLite database.

Copy the project files to `/opt/bnsn-replay-center` (for example with `rsync` or `scp` from your Mac). Keep `private-replays/` out of any static/public web directory. On the server:

```bash
cd /opt/bnsn-replay-center
sudo -u bnsn-replay python3 -m venv venv
sudo -u bnsn-replay ./venv/bin/pip install -r requirements.txt
```

### 2. Configure secrets

Generate a secret key and create the environment file. Use a unique admin password; do not put secrets in the repository.

```bash
openssl rand -hex 32
sudo nano /etc/bnsn-replay-center.env
sudo chown root:root /etc/bnsn-replay-center.env
sudo chmod 600 /etc/bnsn-replay-center.env
```

Use this content, replacing both secret values:

```ini
REPLAY_SECRET_KEY=PASTE_THE_GENERATED_RANDOM_VALUE
REPLAY_ADMIN_PASSWORD=USE_A_LONG_UNIQUE_PASSWORD
REPLAY_DATABASE=/var/lib/bnsn-replay-center/replays.sqlite3
REPLAY_STORAGE_DIR=/var/lib/bnsn-replay-center/replays
COOKIE_SECURE=1
TRUST_PROXY=1
USE_X_ACCEL_REDIRECT=1
```

### 3. Set the domain and HTTPS

Point the DNS `A` record `replays.bnsn.online` to `YOUR_SERVER_IP`. The certificate for this host is issued by Let's Encrypt and renews automatically. The Nginx config also redirects the previous host, which requires its existing certificate. If recreating this deployment, request the new certificate with `sudo certbot certonly --nginx -d replays.bnsn.online` before installing `deploy/nginx-replay-center.conf`:

```bash
sudo cp deploy/nginx-replay-center.conf /etc/nginx/sites-available/bnsn-replay-center
sudo ln -sfn /etc/nginx/sites-available/bnsn-replay-center /etc/nginx/sites-enabled/bnsn-replay-center
sudo nginx -t
sudo systemctl reload nginx
```

Make sure inbound ports 80 and 443 are allowed by the server firewall and DigitalOcean Cloud Firewall, if enabled. Do not expose port 8017 publicly; Gunicorn binds only to localhost.

### 4. Install and start the service

```bash
sudo cp deploy/bnsn-replay-center.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bnsn-replay-center
sudo systemctl status bnsn-replay-center
sudo journalctl -u bnsn-replay-center -n 50 --no-pager
```

Open the HTTPS site and `/admin/login`. Submit a small replay from a phone and desktop, confirm it appears in the review desk, preview/download it while signed in, and verify direct requests to `/_private_replays/<stored-file-name>` are denied by Nginx. The private Nginx location is `internal`, so external callers cannot fetch a stored file directly.

### 5. Operations and storage

```bash
df -h
sudo du -sh /var/lib/bnsn-replay-center/replays
sudo journalctl -u bnsn-replay-center -f
```

Back up the SQLite database and replay directory together. Deleting a replay in the review desk removes both its database row and video. The app does not automatically prune old files or back up data. The 10 GiB cap applies to stored replay videos; leave additional server space for Nginx's temporary request buffering and backups. Uploads are streamed from the Werkzeug temporary file to disk in 1 MiB chunks; Gunicorn is limited to two workers and two threads for the 1 GB RAM host.

For updates, copy the new app files into `/opt/bnsn-replay-center`, reinstall requirements if they changed, then run `sudo systemctl restart bnsn-replay-center`. Keep `/var/lib/bnsn-replay-center` and `/etc/bnsn-replay-center.env` intact.

For the 1 GiB upload limit, Nginx must also allow a 1026 MiB request body to cover the video plus multipart form data. The deployed site config is `/etc/nginx/sites-available/bnsn-replay-center`; after installing this release, confirm its `client_max_body_size 1026m;` setting and run `sudo nginx -t && sudo systemctl reload nginx`. A single upload can temporarily use about 1 GiB of disk space for Nginx buffering, so check `df -h` and avoid simultaneous large uploads on a low disk.

## Local development

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export REPLAY_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export REPLAY_ADMIN_PASSWORD='choose-a-local-password'
export COOKIE_SECURE=0
python app.py
```

The app is then available at `http://127.0.0.1:8000`; open `/admin/login` for the reviewer view. Local uploads go to `private-replays/` by default. Treat those files as private and do not serve that directory from a web server.

## Current scope and later integration

There is no Discord bot token, webhook, API call, clan API integration, account linking, or public replay gallery in this version. The SQLite records include the submission and consent fields needed for a later, separately tested integration. A future bot adapter can read approved replay metadata through a private endpoint or scheduled export after authentication and retention rules are agreed.
