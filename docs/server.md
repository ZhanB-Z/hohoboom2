# Server

How the game is hosted, and how to set up the same server from scratch.

## Where it runs
- Address: https://185-32-85-29.sslip.io
- A virtual machine in Yandex Cloud, Kazakhstan region (Karaganda): Ubuntu 26.04, 2 vCPU at 20%, 2 GB RAM, 15 GB SSD, static public IP 185.32.85.29.
- sslip.io is a free service: a name like `185-32-85-29.sslip.io` points to the IP written in it. This gives the server a name, so it can get an HTTPS certificate without buying a domain.
- Caddy serves the files and gets the certificate from Let's Encrypt; it renews it by itself.

## Update the game
After pushing to GitHub:
```
ssh hohoboom "sudo git -C /var/www/hohoboom pull"
```
No restart is needed.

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

### 6. Caddy settings
```
sudo tee /etc/caddy/Caddyfile > /dev/null <<'EOF'
NAME {
	root * /var/www/hohoboom
	@hidden path /.git /.git/* /tools/* /.gitignore
	respond @hidden 404
	encode zstd gzip
	file_server
}
EOF
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
- `@hidden` … `404` keeps `.git` (the whole repository history) and the `tools` scripts closed.
- `encode` compresses files, so the game loads faster.
- With a name instead of `:80`, Caddy gets the certificate, turns on HTTPS and redirects http to https.

If the site does not open: `sudo journalctl -u caddy --no-pager -n 30`.

## Moving to another server
1. Set up the new server with the steps above.
2. Use the new IP in `NAME` (or point your domain to it).
3. Change the `og:image` address in `index.html`: link previews need the full address.
4. In the old cloud, delete the VM, its disk, snapshots and the static IP. A static IP is billed even without a VM.

## Own domain
Not bought yet. A `.kz` domain requires the site to be hosted in Kazakhstan and to have an HTTPS certificate (KazNIC rules, item 16).
