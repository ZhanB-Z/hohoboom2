# Server

How the game is hosted, and how to set up the same server from scratch.

## Where it runs
- Address: https://185-32-85-29.sslip.io
- A virtual machine in Yandex Cloud, Kazakhstan region (Karaganda): Ubuntu 26.04, 2 vCPU at 20%, 2 GB RAM, 15 GB SSD, static public IP 185.32.85.29.
- sslip.io is a free service: a name like `185-32-85-29.sslip.io` points to the IP written in it. This gives the server a name, so it can get an HTTPS certificate without buying a domain.
- Caddy serves the files and gets the certificate from Let's Encrypt; it renews it by itself.
- The records API (FastAPI) runs on the same server as a systemd service; Caddy sends /api/ requests to it. The database is one SQLite file, /var/lib/hohoboom/scores.db, copied every night to /var/backups/hohoboom (kept 14 days).

## Update the game
After pushing to GitHub:
```
ssh hohoboom "sudo git -C /var/www/hohoboom pull"
```
If `server/` changed, also:
```
ssh hohoboom "sudo /opt/hohoboom/venv/bin/pip install -r /var/www/hohoboom/server/requirements.txt && sudo systemctl restart hohoboom-api"
```

## Game stats
The game sends the events of each run to `/api/events`; they are stored in the `events` table of the same database. `server/report.py` reads a copy of the database and prints the report; it changes nothing.

On the server, from last night's copy:
```
ssh hohoboom 'sudo python3 /var/www/hohoboom/server/report.py /var/backups/hohoboom/$(ls /var/backups/hohoboom | tail -1)'
```
For data up to this minute, make a fresh copy first: `ssh hohoboom "sudo systemctl start hohoboom-backup"`.

On your computer: download a copy (step 8), then
```
python3 server/report.py scores-backup.db
```
`--version 0.48.0` at the end shows one version of the game only: use it to compare before and after a balance change.

## Start a new leaderboard season
The leaderboard can show only the runs from a given moment, for example from the start of a contest. Older runs stay in the database and come back if the setting is returned to `None`.
1. In `server/app.py`, set `SEASON_START`. The time is UTC: `'2026-12-15'` starts at 05:00 in Kazakhstan, `'2026-12-14T19:00:00Z'` at midnight.
2. Push, then on the server:
```
ssh hohoboom "sudo git -C /var/www/hohoboom pull && sudo systemctl restart hohoboom-api"
```

## Set up a new server
In the commands below, replace `IP` with the server's address, `NAME` with its name (for example `1-2-3-4.sslip.io` or your own domain), and `USER` with the login.

### 1. SSH key (on your computer)
```
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_hohoboom -C "hohoboom-vps"
pbcopy < ~/.ssh/id_ed25519_hohoboom.pub
```
When creating the VM, choose a plain Ubuntu LTS image (not a Marketplace product), set the login to `USER` and paste the public key.

Add to `~/.ssh/config`:
```
Host hohoboom
    HostName IP
    User USER
    IdentityFile ~/.ssh/id_ed25519_hohoboom
    IdentitiesOnly yes
```
Then `ssh hohoboom` logs in.

### 2. Base system
```
sudo apt update
sudo apt upgrade -y
cat /var/run/reboot-required 2>/dev/null || echo "no reboot needed"
sudo sshd -T | grep -E "^(passwordauthentication|permitrootlogin|pubkeyauthentication)"
systemctl is-enabled unattended-upgrades
```
Expected: `passwordauthentication no`, `pubkeyauthentication yes`, `permitrootlogin prohibit-password`, `enabled`.

### 3. Firewall
Allow SSH before turning the firewall on, otherwise it cuts the current connection.
```
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status verbose
```
Check that `ssh hohoboom` still works from a second terminal window before closing the first one.

### 4. Caddy
```
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl git
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install -y caddy
```

### 5. Game files
```
sudo git clone https://github.com/ZhanB-Z/hohoboom2.git /var/www/hohoboom
```

### 6. Records API
```
sudo apt install -y python3-venv
sudo python3 -m venv /opt/hohoboom/venv
sudo /opt/hohoboom/venv/bin/pip install -r /var/www/hohoboom/server/requirements.txt
sudo cp /var/www/hohoboom/server/deploy/hohoboom-api.service /var/www/hohoboom/server/deploy/hohoboom-backup.service /var/www/hohoboom/server/deploy/hohoboom-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now hohoboom-api hohoboom-backup.timer
curl -s http://127.0.0.1:8000/api/health
```
Expected: `{"ok":true}`. If not: `sudo journalctl -u hohoboom-api --no-pager -n 30`.

The service runs as a temporary user with no rights except writing to /var/lib/hohoboom, and listens only on 127.0.0.1: from outside it is reached only through Caddy.

### 7. Caddy settings
The settings are in `server/deploy/Caddyfile`; with a new name, change its first line.
```
sudo cp /var/www/hohoboom/server/deploy/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
- `/api/*` goes to the records API, everything else is the game's files.
- `@hidden` … `404` keeps `.git` (the whole repository history), the `tools` scripts and the server code closed.
- `encode` compresses files, so the game loads faster.
- With a name instead of `:80`, Caddy gets the certificate, turns on HTTPS and redirects http to https.

If the site does not open: `sudo journalctl -u caddy --no-pager -n 30`.

### 8. Backups
The timer copies the database every night at 04:00 (server time) to /var/backups/hohoboom and keeps 14 days of copies. Make a copy now and check:
```
sudo systemctl start hohoboom-backup
ls -l /var/backups/hohoboom
```
A copy on the same disk does not help if the whole server is lost, so now and then download one to your computer:
```
ssh hohoboom "sudo cat /var/backups/hohoboom/\$(sudo ls /var/backups/hohoboom | tail -1)" > scores-backup.db
```

## Moving to another server
1. Set up the new server with the steps above.
2. Copy the database: stop the API on the old server (`sudo systemctl stop hohoboom-api`), download the latest copy (step 8), upload it to the new server as /var/lib/hohoboom/scores.db, then restart the API there.
3. Use the new IP in the Caddyfile name (or point your domain to it).
4. Change the `og:image` address in `index.html`: link previews need the full address.
5. In the old cloud, delete the VM, its disk, snapshots and the static IP. A static IP is billed even without a VM.

## Own domain
Not bought yet. A `.kz` domain requires the site to be hosted in Kazakhstan and to have an HTTPS certificate (KazNIC rules, item 16).
