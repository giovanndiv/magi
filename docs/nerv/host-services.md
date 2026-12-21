# Host services, backups and alerting

> Read before touching systemd units, cron, sudoers, backups, Vaultwarden service secrets or alerting. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## Host Services (outside Docker)

- **claude-rc**: the Claude Code Remote Control server is supervised by the systemd *user* unit `~/.config/systemd/user/claude-rc.service`. It runs `~/bin/claude-rc.sh` in tmux session `claude`, restarts on exit and starts at boot (linger is enabled for gendo).
- **Sudoers drop-ins for Claude** (NOPASSWD, narrow):
  - `/etc/sudoers.d/90-claude-storage`: smartctl, wipefs, parted, mkfs.ext4, blkid, chattr, mount, umount, findmnt, chown, mkdir, cp, install, getfattr and `systemctl daemon-reload`.
  - `/etc/sudoers.d/91-claude-mount`: `systemctl start mnt-data.mount`.
  - Anything else needs the user's password.
- **k3s: removed 2026-12-05** (T-0087 decision D-1). It had been idle for 171 days with only system pods (no workloads, volumes, Helm charts or ingresses), its admin kubeconfig was world-readable (mode 644, root-equivalent), and its API (:6443) and kubelet (:10250) listened on all interfaces. It was uninstalled with the official `k3s-uninstall.sh`. Docker, Traefik, ufw, Tailscale and the storage pool were verified unaffected. Docker Compose is the only deployment model. Leftover: `/etc/rancher/node` (root-only node password file, harmless; remove with sudo if desired).
- **AT-Field ingress (PR #66 cutover)**: `/etc/sysctl.d/60-at-field-nonlocal-bind.conf` sets `net.ipv4.ip_nonlocal_bind=1` so Docker can publish Traefik on the AT-Field IPv4 even if Docker starts before `tailscaled` assigns it (a restart policy never retries a container that failed to start). The `DOCKER-USER` drop rule lives in a marked block at the end of `/etc/ufw/after.rules`. Both are documented, with rollback, in `docs/playbooks/AT_FIELD_WEB_ACCESS.md`.
- **Journal access**: gendo is not in `adm` or `systemd-journal`, so `journalctl` as gendo shows nothing from system units. Use `sudo journalctl ...`, or `systemctl show <unit> -p ...Timestamp...` for ordering checks.
- **Service secrets via Vaultwarden**: Vaultwarden org `magi`, collection `services`, is shared between the user's account (Owner) and the service account `magi-agent@geo-front.net` (member, "Edit items"). The `bw` CLI on nerv runs as that service account.
  - **Store** service credentials there: tracker API keys, passkeys and RSS keys as hidden custom fields on the login item. Claude can then read and rotate them without the user pasting anything.
  - **Use:** `S=$(bw unlock --passwordfile ~/.config/bw-service-pass --raw); bw sync --session "$S"; ...; bw lock`.
  - **Never print values.** Pass secrets to curl through mode-600 files (`-H @file`, `--data-binary @file`), not argv.
  - **If `bw status` says `unauthenticated`**, re-login with `bw login magi-agent@geo-front.net --passwordfile ~/.config/bw-service-pass`.
  - **Personal passwords stay in the user's personal vault**, which the service account cannot see.
  - **AdGuard Home admin** credentials are in `services` ("AdGuard Home admin"), so agents can use the AdGuard API.
- **Secret config files are mode 600** (gendo-owned files holding passwords, keys or tokens; set 2026-12-07). Create new secret files at 600.
- **Container secret files** live in `~/.config/magi/` (directory mode 700, files 600, outside the repo and blocked for the bot). They mirror a Vaultwarden `services` item and are bind-mounted read-only into the container. First one: `homepage-qbittorrent-password` (2026-12-20), mirroring "qBittorrent WebUI"; see `docs/nerv/setup.md`.
- **Jellyfin 24h scheduled tasks** (clean log, clean cache, subtitles, audio normalization) also have daily triggers at 04:30–05:00. An interval trigger re-arms on every restart, so frequent restarts had postponed them for months. Keep the daily triggers.

## Backups

- **Local restic** (interim): `~/bin/magi-local-backup.sh`, gendo cron 03:17, repo `/mnt/disk1/backups/restic-magi`, log `~/backups/restic-magi.log`. Do a restore test monthly. The repo password is also kept off-server.
  - The repo is deliberately on disk1 (a different disk from the NVMe), so it also appears in the pool as `/mnt/data/backups` (mode 700). Any bulk operation on `/mnt/data` (`chown -R`, `chmod -R`, `hardlink`, cleanup scripts) must skip `backups/`.
- **Vaultwarden offsite:** `vaultwarden-backup` uploads a daily AES-256 7z archive (`ZIP_TYPE=7z`, since 2026-12-07) to Google Drive. It includes the db and the whole `vw-data` (including `rsa_key.pem`). The previous password still opens the remaining `.zip` archives until 2027-01-07. Restore per `vaultwarden/README.md`.
- **Recovery secrets** (zip password, `bw` service password, Vaultwarden master password, restic password) are kept off-server in owner-held copies. Source item: "nerv recovery secrets" in Vaultwarden `services`. The AirVPN WireGuard keys (`.env` `AIRVPN_*`; "AirVPN nerv-vpn-exit" in `services` for vpn-exit) are not recovery secrets: if lost, generate new ones in the AirVPN Client Area (Devices, Config Generator).
- **Still pending:** offsite backup of `~/magi` (D-2). The rclone shared Google client_id is retiring; switch to the owner's own client_id (see backlog).

## Alerting (ntfy + Healthchecks.io)

- **Status:** in the repo, not deployed until the owner steps in `alerting/README.md` are done (accounts, tokens, crontab, timer).
- **ntfy** (`ntfy/`, profile `ntfy`, `at-field-admin`) is the only push channel. Containers publish to `http://ntfy:80/nerv-alerts`; host processes use `https://ntfy.geo-front.net`. Apps and scripts get the write-only publisher token; only the phone gets the owner token. Config is `ntfy/server.yml` (mode 600, gitignored).
- **Healthchecks.io** (hosted) is the dead-man switch: `hb-nerv` (5-min heartbeat), `restic-local` (via `alerting/hc-run.sh` on the 03:17 cron), `vw-backup` (vaultwarden-backup `PING_URL_WHEN_*`). Pings use the project ping key plus slug; the key lives only in Vaultwarden and mode-600 files, never argv.
- **`alerting/nerv_alert.py`** (gendo systemd user timer, 5 min) is read-only: disks and mounts, SMART, containers and restart loops, both Gluetun tunnels (real egress from qbittorrent and nerv-vpn-ts, leak check), PT H&R guard, AdGuard and DNS, Traefik and cert, backup freshness. Messages never carry IPs, tracker or torrent names, URLs or secrets. Its live config `alerting/alerting.json` is gitignored and copied from the tracked `alerting/alerting.example.json`; when adding a critical container or tunnel, add it to both.

## MAGI Daily Follow-Through (followthrough/)

- **Status:** in review, not deployed. Replaces the ChatGPT scheduled task of the same name, which ChatGPT auto-pauses when results go unviewed.
- A gendo systemd user timer (12:00 ET) runs `followthrough/magi_followthrough.py`. It reads open life tasks with the read-only `nerv_reader` bridge key (writes return 403) and private iCal feeds, then asks `codex exec` (ChatGPT plan, read-only sandbox, no tools) for at most one push. The push goes outbound to CASPER `/api/push/notify` with an Access service token. It is quiet by default and never repeats an unchanged item.
- Secrets live in `~/.config/magi-followthrough/env` (mode 600, enforced), written by `followthrough/setup-secrets.sh` from Vaultwarden `services`. The job never writes tasks or Calendar, and its log never carries task text. See `followthrough/README.md`.
