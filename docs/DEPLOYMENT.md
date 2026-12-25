# Deployment Guide — Debian 13 + Tailscale Serve (Phase 8)

Personal AI Chatbot V1.0 runs locally inside Docker Compose bound exclusively to `127.0.0.1:8080`, with private HTTPS and remote device access handled by **Tailscale Serve**. There is **no public internet exposure**.

## 1. Debian 13 Host Prerequisites

```bash
# Ensure Docker starts automatically on boot
sudo systemctl enable --now docker
docker --version
docker compose version

# Install Tailscale (official guide: https://tailscale.com/download/linux)
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Verify Tailscale HTTPS certificates are enabled in your Tailscale admin console (**DNS → MagicDNS & HTTPS Certificates**).

## 2. Production Environment Configuration

```bash
cd /mnt/ai/chatbot/personal-ai-chatbot
cp -n .env.example .env
```

Edit `.env` for Tailscale Serve HTTPS:

```ini
PROVIDER_MODE=gemini
GEMINI_API_KEY=<your-standalone-free-tier-key>
DEFAULT_MODEL=gemini-2.5-flash-lite
GEMINI_LIVE_MODEL=gemini-live-1

# Enable Secure flag on HttpOnly session cookies once accessed via Tailscale HTTPS
SESSION_COOKIE_SECURE=true
```

> **Note:** When testing directly over plain local `http://127.0.0.1:8080` (without Tailscale Serve), keep `SESSION_COOKIE_SECURE=false`; browsers will drop `Secure` cookies on plain HTTP (except sometimes `localhost`).

## 3. Build & Start Stack

```bash
cd /mnt/ai/chatbot/personal-ai-chatbot
docker compose build
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:8080/health
```

Both containers use `restart: unless-stopped`, run as non-root users (`appuser` UID 1000 and `nginx` UID 101), apply `security_opt: no-new-privileges:true`, and include healthchecks so the stack recovers automatically after crashes or Debian reboots.

## 4. Enable Tailscale Serve (Private HTTPS)

Proxy private tailnet HTTPS traffic to the loopback-bound Nginx frontend:

```bash
sudo tailscale serve --bg http://127.0.0.1:8080
sudo tailscale serve status
```

Tailscale Serve automatically terminates TLS and forwards `X-Forwarded-Proto: https` and `X-Forwarded-For`. `frontend/nginx.conf` preserves `X-Forwarded-Proto` via `map` so `Secure` session cookies, unbuffered SSE (`/api/chat/stream`), and WebSockets (`/ws/voice`) work seamlessly on **Desktop browsers and iPhone Safari**.

To disable Tailscale Serve later:

```bash
sudo tailscale serve reset
```

## 5. Backups & Restore

### Manual Backup

```bash
cd /mnt/ai/chatbot/personal-ai-chatbot
./scripts/backup.sh
```

Creates `backups/chatbot_<YYYYMMDD_HHMMSS>.tar.gz` (`chmod 600`) containing:
- `db/chatbot.sqlite3` (WAL-safe online snapshot via `sqlite3.Connection.backup()`)
- `uploads/`
- `artifacts/`
- `manifest.txt` (SHA-256 checksums)

Old archives beyond `KEEP_BACKUPS` (default `14`) are pruned automatically.

### Manual Restore

```bash
cd /mnt/ai/chatbot/personal-ai-chatbot
./scripts/restore.sh backups/chatbot_<YYYYMMDD_HHMMSS>.tar.gz
```

Verifies archive path safety, SHA-256 checksums, and `PRAGMA integrity_check` **before** stopping the backend, restores all three Docker volumes, fixes ownership (`1000:1000`), and restarts the stack.

### Optional Automated Daily Backup (cron)

```cron
# Run daily at 03:15 local time via crontab -e
15 3 * * * /mnt/ai/chatbot/personal-ai-chatbot/scripts/backup.sh >> /var/log/chatbot-backup.log 2>&1
```

### Optional Automated Daily Backup (systemd timer)

`/etc/systemd/system/chatbot-backup.service`:
```ini
[Unit]
Description=Personal AI Chatbot backup

[Service]
Type=oneshot
WorkingDirectory=/mnt/ai/chatbot/personal-ai-chatbot
ExecStart=/mnt/ai/chatbot/personal-ai-chatbot/scripts/backup.sh
```

`/etc/systemd/system/chatbot-backup.timer`:
```ini
[Unit]
Description=Daily backup timer for Personal AI Chatbot

[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable with:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now chatbot-backup.timer
```
