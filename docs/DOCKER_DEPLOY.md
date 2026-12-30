# Continuum Docker Deployment & Self-Test Guide

Run Continuum 24/7 as a headless Docker daemon serving the **Web Studio**, **Mobile `#remote` Controller**, **Bidirectional Ratings Sync**, **Scheduled Flow**, and **Native Mac Companion RPC** on port `8765`.

> [!CAUTION]
> **Private LAN / VPN Only — Do Not Expose to the Public Internet:** Never port-forward port `8765`, expose `CADENCE_HEADLESS_ADMIN=1` on a public domain, or route Continuum through an unauthenticated public tunnel/reverse proxy. Access Continuum only over your trusted home LAN or a private VPN (Tailscale, WireGuard). Provided **"as-is"** under GPLv3 with no warranty or liability.

---

## Prerequisites

- **Docker Engine** and **Docker Compose v2** on your host.
- At least one running music server ([Plex](https://www.plex.tv/media-server-downloads/), [Navidrome](https://www.navidrome.org/), or [Jellyfin](https://jellyfin.org/)) reachable from the container.
- Optional companion tools ([AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI), [LM Studio](https://lmstudio.ai/) / [Ollama](https://ollama.com/), Last.fm, ListenBrainz / Koito, Hevy) can be connected later in **Settings → Vault & Backups** — see [`README.md`](../README.md#requirements--optional-companion-tools) for links and Continuum connection fields.

---

## 1. Quick Start (5 Minutes)

From the repository root:

```bash
# 1. Create persistent data, backup, and secret directories
mkdir -p docker/cadence-data docker/cadence-backups docker/secrets

# 2. Create your Vault master passphrase (keep this safe!)
printf 'your-strong-vault-passphrase' > docker/secrets/vault_passphrase
chmod 600 docker/secrets/vault_passphrase
```

Open [`docker/docker-compose.yml`](../docker/docker-compose.yml) and uncomment `CADENCE_HEADLESS_ADMIN=1` so you can enter your Plex, Navidrome, Jellyfin, and AI keys directly from the browser:

```yaml
    environment:
      - TZ=America/New_York
      - CADENCE_APP_SUPPORT_DIR=/data
      - CADENCE_BACKUP_DIR=/backups
      - CADENCE_VAULT_PASSPHRASE_FILE=/run/secrets/vault_passphrase
      - CADENCE_HEADLESS_ADMIN=1
```

Build and start the container:

```bash
docker compose -f docker/docker-compose.yml up -d --build
```

---

## 2. Pair Your Browser or Phone

Generate a one-time 6-character pairing code:

```bash
docker compose -f docker/docker-compose.yml exec cadence python3 /app/cli_actions.py --web-pair-code
```

Open `http://<your-docker-host>:8765` (or HTTPS via Tailscale Serve / Caddy), enter the pairing code, and you're in.

*(Optional: to connect a second Mac as a **Remote Client**, run `--pair-companion` instead and enter the 8-character code in **Setup Wizard → Connect to Host…**.)*

---

## 3. Configure Servers & Backups in the Web UI

1. Go to **Settings → Vault & Backups** (visible when `CADENCE_HEADLESS_ADMIN=1` and your paired device has Edit permission).
2. Enter your Vault master passphrase to unlock a 10-minute in-memory admin session.
3. Fill in your **Media Servers** (`PLEX_URL` + `PLEX_TOKEN`, `NAVIDROME_URL` + `NAVIDROME_USERNAME` + `NAVIDROME_PASSWORD`, and/or `JELLYFIN_URL` + `JELLYFIN_API_KEY`) and optional AI / Hevy keys.
4. Click **Save to Encrypted Vault** (secrets are written to `/data/vault.enc`—never plaintext `.env`—and never sent back to the browser).
5. Go to **Settings → Music Sources & Sync** and run **Incremental Sync** on your enabled server(s).

---

## 4. HTTPS & Reverse Proxy Notes (Optional)

- **Built-in LAN HTTPS:** Enable TLS with `docker compose -f docker/docker-compose.yml exec cadence python3 /app/cli_actions.py --web-set '{"tls": true}'` and install `/download/cadence-ca.cer` on your phone/Mac.
- **Tailscale Serve / Caddy / Nginx:** Proxy `https://<your-host>` → `http://127.0.0.1:8765`. Add your proxy subnet or set `trust_reverse_proxy` if needed.
- **Keep It Private:** Bind reverse proxies to your LAN or tailnet interface only—never publish Continuum to the public internet.

---

## 5. Self-Test Checklist

Verify everything works end-to-end:

```bash
# 1. Container healthy & listening
docker compose -f docker/docker-compose.yml ps

# 2. Check status JSON inside container
docker compose -f docker/docker-compose.yml exec cadence python3 /app/cli_actions.py --status | head -n 30

# 3. Preview Bidirectional Plex <-> Navidrome Ratings Sync
docker compose -f docker/docker-compose.yml exec cadence python3 /app/cli_actions.py --sync-ratings --dry-run

# 4. Trigger a manual backup and confirm it lands on the host volume
docker compose -f docker/docker-compose.yml exec cadence python3 /app/cli_actions.py --backup-now
ls -lh docker/cadence-backups/
```

Expected: `continuum-host` is `healthy`, `--sync-ratings --dry-run` returns JSON without errors, and `docker/cadence-backups/cadence_host_backup_manual_*.zip` appears on the host.
