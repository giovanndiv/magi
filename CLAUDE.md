# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Repo Is

A Docker Compose-based self-hosted NAS/media server stack with an NGE (Neon Genesis Evangelion) theme — the repo name `magi` refers to the NERV supercomputer system. It orchestrates services for media management (*arr apps), torrenting via VPN, media playback, and various optional self-hosted tools. All services run behind a Traefik reverse proxy with TLS via Let's Encrypt (Cloudflare DNS challenge).

The NGE theme is intentional and consistent throughout — naming, comments, docs, and homepage branding all follow it. Do not treat these as placeholder names to be normalized.

| Concept | Name | NGE Reference |
|---|---|---|
| Stack | `magi` | NERV's three supercomputers |
| Machine hostname | `nerv` | NERV HQ |
| Domain | `geo-front.net` | GeoFront |
| Standard user | `shinji` | Shinji Ikari |
| Admin/root user | `gendo` | Gendo Ikari |
| Tailscale network | AT-Field | Absolute Terror Field |

Use "AT-Field" when referring to Tailscale in comments, commit messages, and documentation.

## Working Style & Preferences

**Before writing any Docker Compose service, configuration, or CLI commands:**
- Always consult official documentation first. Do not guess at syntax, image names, environment variables, or CLI flags.
- For Recyclarr: https://recyclarr.dev
- For Docker Compose services: check the official image documentation on Docker Hub or the project's GitHub
- For CLI tools: run --help or check official docs before suggesting commands
- If unsure about a command's syntax, say so explicitly rather than guessing

**Git workflow — two patterns depending on importance:**

For important changes (compose changes, config changes, anything that affects running services):
```bash
git add . && git commit -m "your message" && git push origin branch-name && gh pr create --base master --head branch-name --title "your title"
```
Then request the review and wait for it to really finish. The script posts `@claude review`, waits for the claude.yml run, flags a stub run and prints the review comment:

scripts/claude-review.sh <PR_NUMBER>

Do not poll comments for "Claude finished": the bot's placeholder comment contains it too. After the script ends, stop completely. Print the review comment, list each issue as a numbered item, and wait for the user to tell you which ones to fix before doing anything. Address any issues, force push, then merge:
```bash
gh pr merge --merge && git checkout master && git pull origin master && git branch -d branch-name && git push origin --delete branch-name
```
Then on server: `cd ~/magi && git pull origin master`

For unimportant changes (docs only, minor fixes):
```bash
git add . && git commit -m "your message" && git push origin branch-name && gh pr create --base master --head branch-name --title "your title" && gh pr merge --merge && git checkout master && git pull origin master && git branch -d branch-name && git push origin --delete branch-name
```
Then on server: `cd ~/magi && git pull origin master`

**Architect/developer split**: Claude Chat acts as architect and decision-maker. Claude Code is the executor. When Claude Chat generates a prompt for Claude Code, always include: read CLAUDE.md first, exact changes to make, which git workflow to use, branch name, and PR title.

**Healthchecks**: Always use wget instead of curl — curl is often not available in minimal images. Always include timeout and start_period. Check cleanuparr as the reference pattern.

**Env vars and container labels**: After adding a new variable to .env on the server, any container using that variable in labels needs --force-recreate, not just restart. If compose config fails with a missing file error, fix the missing file first — it breaks variable resolution globally.

**Always use `gh pr create --base master --head branch-name`** — never use the GitHub web UI for PRs as it defaults to the upstream repo base.

**When you need file contents from the user**, provide the exact command to get them. Examples:
- Need CLAUDE.md: `cat ~/magi/CLAUDE.md | clip.exe`
- Need docker-compose.yml: `cat ~/magi/docker-compose.yml | clip.exe`
- Need git diff: `git diff | clip.exe`
- Need recyclarr config: `cat ~/magi/recyclarr/configs/recyclarr.yml | clip.exe`
Never assume file contents — always ask and provide the command.

**When showing compose or config changes:** always show the complete updated block, not just the diff or a description of what changed.

**When something isn't working:** look up the official docs or error message before suggesting fixes. Acknowledge uncertainty explicitly rather than guessing. Never let the user run a command you are not confident about.

**When checking system logs on nerv:** gendo cannot read the system journal; an empty `journalctl` result as gendo is not evidence of a clean log. Use `sudo journalctl`.

**When debugging a failing CI job:** read the actual error output before theorizing about environmental changes. A coincident dependency update is a plausible-looking red herring; `"is_error": true` and `"total_cost_usd": 0` in the run log are evidence.

**Communication:**
- When wrong or guessing, say so immediately
- Do not repeat yourself — if the user confirms something is done, move on
- Do not over-explain decisions the user has already made
- When the user implies they want speed, skip hand-holding
- Give clear recommendations when asked "should I do X or Y" — not "it depends"
- Don't suggest backlog items as new ideas

**Session management:**
- At the end of every session, remind the user to update docs/backlog/CLAUDE.md and offer to generate the update prompt
- Summarize what was completed and what is still pending at wrap-up
- When the conversation becomes long and slow to respond, proactively suggest starting a new session and provide the cat commands needed to bring the new session up to speed

**Config and file changes:**
- When editing recyclarr.yml, docker-compose.yml, or any config file, always ask for the current contents first before generating changes
- Never generate a partial config — always show the complete file or block
- When switching tools (e.g. Recyclarr → Profilarr), clearly state upfront what needs to be cleaned up from the old tool before setting up the new one

**Claude Code prompt format**: write all prompts as plain text with no markdown code fences (no triple backticks). Yaml and bash blocks go inline with plain indentation. No nested formatting.

**Adding a new service**: To add a new service, follow docs/playbooks/ADD_SERVICE.md.

**Removing a service**: To decommission a service, follow docs/playbooks/REMOVE_SERVICE.md.

**Configuring a service**: To configure a service whose value lives in a hand-authored config file (secrets, external APIs, or destructive actions), follow docs/playbooks/CONFIGURE_SERVICE.md.

**Log inspection workflow**: for large log files use `docker compose logs <service> --since 24h > /tmp/service.log` then scp from server to local machine for review. The Samba share at `/mnt/data` can also be used if write permissions are correct (`sudo chown -R 1000:1000 /mnt/data` if needed).

**Private tracker opsec**: never name specific private trackers in docs, commits, or comments. Use generic terms like "private tracker", "PT", or abbreviations agreed with the user. Never include IRC addresses, invite commands, passkeys, or tracker-specific operational details in any tracked file.

**Secret scanning**: gitleaks runs on every PR (and on push to master) via `.github/workflows/gitleaks.yml`, with custom rules in `.gitleaks.toml` for this repo's exposure surface (PT passkeys/announce URLs, *arr and Prowlarr API keys, RFC1918 addresses). Two conventions must be preserved when editing `.gitleaks.toml`: (1) allowlist scoping — the `@sha256:` image-digest exemption uses `regexTarget = "line"`, but placeholder-token exemptions (`REPLACE_ME`, `changeme`, `adminadmin`, `${...}`, `{{...}}`, `<...>`) MUST use `regexTarget = "match"` so a real secret sharing a line with a placeholder is still caught; an over-broad line-scoped allowlist fails silently. (2) Pinning — the workflow pins `GITLEAKS_VERSION` and SHA-pins `actions/checkout` and `gitleaks-action`; do not revert these to floating tags, as this is the supply-chain/secret-hygiene workflow itself. To scan full history locally: `gitleaks git --config .gitleaks.toml --redact -v` (needs gitleaks >= 8.18.0 for per-rule allowlist syntax).

## Deployment Context

- **Host**: HP EliteDesk 800 G4 **SFF**, i7-8700, 16GB RAM, headless Debian. Full inventory is under Hardware below.
- **Machine hostname**: `nerv` (prompt: `shinji@nerv:~$`)
- **Stack name**: `magi`
- **Domain**: `geo-front.net`
- **Remote access**: Tailscale, referred to as the **AT-Field** in comments and docs (service names resolve to the AT-Field IPv4 on and off home Wi-Fi)
- **Users**: `shinji` (standard, runs services), `gendo` (admin/sudo)
- **Storage**: 2×14TB drives pooled with `mergerfs` (`category.create=pfrd`), **no parity** by choice; mounted at `/mnt/data`. As of 2026-12-05 the pool runs on disk1 only. disk2 failed SMART and a warranty replacement is pending. See Storage below.
- **Boot drive**: 128GB NVMe (OS + all service configs under `~/magi`). A 1TB replacement is planned.
- **Provisioning**: Ansible playbook under `ansible/` handles host setup (packages, users, mounts, Docker, Tailscale/AT-Field)

## Commands

**Start all services:**
```bash
docker compose up -d
```

**Start with specific optional profiles:**
```bash
COMPOSE_PROFILES=lidarr,sabnzbd docker compose up -d
```

**View logs for a service:**
```bash
docker compose logs -f <service>
```

**Validate docker-compose config (used in CI):**
```bash
cp .env.example .env
docker compose config
```

**First-time setup** — update base URLs and extract API keys into `.env`:
```bash
./update-config.sh
```

**Update permissions for DATA_ROOT** (per TRaSH guides):
```bash
source .env
sudo chown -R shinji:shinji $DATA_ROOT
sudo chmod -R a=,a+rX,u+w,g+w $DATA_ROOT
```

## Architecture

### Compose File Structure

The main `docker-compose.yml` defines core services. Optional services live in subdirectory compose files that are loaded via `COMPOSE_FILE` in `.env`:

- `adguardhome/docker-compose.yml`
- `immich/docker-compose.yml`
- `joplin/docker-compose.yml`
- `tandoor/docker-compose.yml`
- `homeassistant/docker-compose.yml`
- `vaultwarden/docker-compose.yml`
- `privoxy/docker-compose.yml`
- `paperless/docker-compose.yml`
- `ntfy/docker-compose.yml` (profile `ntfy`; alerting, see below)

Each subdirectory also has its own `README.md` with service-specific notes.

### Networking

All containers share the `nerv` Docker network. Traefik routes all external traffic via subdomain routing — each service gets its own subdomain (e.g., `sonarr.geo-front.net`, `radarr.geo-front.net`). Homepage is served at `magi.geo-front.net`. A wildcard TLS certificate (`*.geo-front.net`) is issued via the Cloudflare DNS challenge so all subdomains share a single cert.

**AT-Field web access (owner decision, 2026-12-06 ET).** Use the AT-Field even on home Wi-Fi; there is no LAN web access. Traefik publishes TCP 80/443 only on the host AT-Field IPv4 (`ATFIELD_BIND_IPV4`). The tailnet policy grants authorized devices access, a host `DOCKER-USER` rule drops AT-Field-addressed traffic that did not arrive on `tailscale0`, and both Traefik entrypoints allowlist the AT-Field range by TCP peer. Service DNS (public A record and the AdGuard `*.geo-front.net` rewrite) points to the AT-Field IPv4. The API/dashboard routes are retired. Traefik has a static address (`TRAEFIK_NERV_IP`) inside `NERV_SUBNET` and outside `NERV_DYNAMIC_RANGE`. Two tiers: all routers except Jellyfin also require `at-field-admin` (`ATFIELD_ADMIN_SOURCERANGE`, owner devices plus nerv's own AT-Field IP); `tag:limited` tailnet devices get Jellyfin only (tailnet grant `tcp:443` to nerv; Vaultwarden and Seerr are owner-only too). The cutover needs six `.env` values: `ATFIELD_BIND_IPV4`, `ATFIELD_SUBNET`, `ATFIELD_ADMIN_SOURCERANGE`, `NERV_SUBNET`, `NERV_DYNAMIC_RANGE`, `TRAEFIK_NERV_IP`. When an owner device is replaced or re-authenticated, update its /32 in `ATFIELD_ADMIN_SOURCERANGE` and force-recreate traefik. Samba, SSH and AdGuard DNS (port 53) are unaffected.

Authorized owner browsers use the arr and qBittorrent UIs without individual logins. Vaultwarden and Jellyfin keep their application authentication. Docker clients must use Docker DNS names (`http://sonarr:8989`, `http://vpn:8080`) with API keys or qBittorrent credentials: a container calling a `*.geo-front.net` URL is blocked. Changing `nerv`'s IPAM needs a whole-project `docker compose down`/`up -d`; a targeted `up -d <svc>` refuses. See [AT-Field deployment and acceptance](docs/playbooks/AT_FIELD_WEB_ACCESS.md) for the runbook, tests and rollback.

**qBittorrent is special**: it runs on the `vpn` container's network (`network_mode: "service:vpn"`), so it can only reach the internet through the AirVPN WireGuard VPN via Gluetun. The VPN container must be healthy before qBittorrent starts. Anything that talks to qBittorrent (Homepage widgets, the arrs, autobrr, cross-seed) uses `http://vpn:8080`, never `http://qbittorrent:8080`.

**Never `docker restart vpn` on its own.** qBittorrent shares the vpn container's network namespace and is not reattached when vpn restarts, so it sits with no network until autoheal restarts it (~10 min). The same goes for `nerv-vpn-ts` (the AirVPN exit node, profile `exit-node`), which sits on its own tunnel, `vpn-exit`. Restart vpn, wait for it to be healthy, then restart qbittorrent; likewise vpn-exit, then nerv-vpn-ts. The daily cron does exactly this at 04:00 and 04:05 (see `docs/setup-runbook.md` §3.9).

#### DNS on the AT-Field

- **Tailnet DNS (Tailscale admin console):** the global nameserver is AdGuard on nerv's AT-Field IP, with **Override DNS** on and **Use with exit node** on. Every tailnet device, including one using an exit node, gets ad blocking and `*.geo-front.net` resolution.
- **Split DNS for `geo-front.net` (2026-12-07):** a second Tailscale nameserver, `1.1.1.1` (custom), restricted to `geo-front.net`, with **Use with exit node** on. Tailnet devices resolve every `*.geo-front.net` name through public DNS, not AdGuard, so CASPER (Cloudflare-hosted) resolves even when nerv or AdGuard is down. Tested: CASPER loaded with AdGuard stopped. Public Cloudflare DNS holds a wildcard `*.geo-front.net` -> AT-Field IPv4, plus specific records for externally hosted sites (specific records win over the wildcard).
- **Adding a `geo-front.net` site:** hosted elsewhere (Cloudflare Workers/Pages, like CASPER): create its record in Cloudflare and nothing else. Hosted on nerv: no DNS record (the wildcard covers it); add Traefik labels per `docs/playbooks/ADD_SERVICE.md`. The AdGuard `*.geo-front.net` rewrite (and its `casper` A/AAAA pass-through exceptions, added 2026-12-07) now only affect clients that query AdGuard directly.
- **nerv itself** runs `tailscale set --accept-dns=false`. Otherwise nerv would depend on its own AdGuard for DNS.
- **Why "Use with exit node" is required:** Gluetun's resolver refuses `geo-front.net` answers (DNS rebinding protection: the answer is a private-range address). Without the tailnet nameserver, a device on nerv-vpn could not resolve the services.
- **Lesson (2026-12-07):** Docker containers copy the host resolver when they start. After any change to nerv's own DNS, restart the containers, or they keep a stale upstream and return SERVFAIL. Exclude vpn, vpn-exit, qbittorrent and nerv-vpn-ts from that restart: they use Gluetun's DNS and are not affected. Never run a blanket `docker restart $(docker ps -q)`; if vpn ever needs a restart, use the vpn → wait healthy → qbittorrent (and vpn-exit → wait healthy → nerv-vpn-ts) sequence above.
- **If nerv is down, tailnet devices lose DNS for everything except `geo-front.net` names** (those go to 1.1.1.1). Turn Tailscale off on the device until nerv is back. Warn the owner before planned maintenance.

### Active Services

All services accessible via subdomain routing on `geo-front.net`:

| Service | URL | Notes |
|---|---|---|
| Homepage | magi.geo-front.net | Main dashboard |
| Sonarr | sonarr.geo-front.net | TV show management |
| Sonarr Anime | sonarr-anime.geo-front.net | Anime series management |
| Radarr | radarr.geo-front.net | Movie management |
| Radarr Anime | radarr-anime.geo-front.net | Anime movie management |
| Prowlarr | prowlarr.geo-front.net | Indexer management |
| qBittorrent | qbittorrent.geo-front.net | Torrent client (via VPN) |
| Jellyfin | jellyfin.geo-front.net | Media server |
| Bazarr | bazarr.geo-front.net | Subtitle management |
| Seerr | seerr.geo-front.net | Media requests |
| Autobrr | autobrr.geo-front.net | Torrent automation |
| Vaultwarden | vaultwarden.geo-front.net | Password manager |
| AdGuard Home | dns.geo-front.net | DNS and ad blocking |
| Profilarr | profilarr.geo-front.net | Quality profile management (replacing Recyclarr) |
| Flaresolverr/Byparr | (internal only) | Cloudflare bypass, port 8191 |
| Kavita | kavita.geo-front.net | Manga library and reader (profile `kavita`), reads `/mnt/data/media/manga` read-only |
| Suwayomi | suwayomi.geo-front.net | Manga downloader, Tachiyomi/Mihon extensions (profile `suwayomi`), writes CBZ to `/mnt/data/media/manga`; runs as fixed UID 1000, no app login (AT-Field admin allowlist only). Needs the `flaresolverr` profile for Cloudflare-protected sources. Pre-create `/mnt/data/media/manga` owned by `USER_ID` before first start |

### Optional Services via Profiles

Some services in `docker-compose.yml` require enabling via `COMPOSE_PROFILES`:
`lidarr`, `sabnzbd`, `flaresolverr`, `calibre-web`, `suggestarr`, `cross-seed`, `cleanuparr`, `dozzle`, `kavita`, `suwayomi`

### Hardware-Specific Overrides

All hardware-specific changes (Intel UHD 630 VA-API devices for Jellyfin, group_add for render access, etc.) go in `docker-compose.override.yml`. Never modify `docker-compose.yml` directly for hardware concerns. Add the override to `COMPOSE_FILE` in `.env`:

```env
COMPOSE_FILE=docker-compose.yml:...:docker-compose.override.yml
```

### Storage

The 14TB data drives (`/mnt/disk1`, `/mnt/disk2`, ext4) are pooled with `mergerfs` at `/mnt/data`.
- **No parity:** SnapRAID is not installed. The pool holds only re-downloadable movies and shows, so a failed drive means re-downloading its files. That was a deliberate decision on 2026-12-05.
- **Irreplaceable data does not belong on the pool.** Service configs and databases live on the NVMe under `~/magi`.
- **Full setup:** see `docs/setup-runbook.md` §1.5, which covers fstab, testing, the proof tests and the single-disk fallback.

Rules that must hold:
- `category.create` must stay non-path-preserving (`pfrd` or `mfs`). Any `ep*` policy breaks hardlinks between `torrents/` and `media/`, and Debian's default is `epmfs`.
- The mergerfs fstab line uses `x-systemd.wanted-by=local-fs.target`, never `nofail`: mergerfs 2.40.2 rejects `nofail` as an unknown option.
- The empty underlying mountpoints `/mnt/disk1`, `/mnt/disk2` and `/mnt/data` are `chattr +i`, so a missing mount can never be written to the boot drive.
- Start or restart the pool with `sudo systemctl start mnt-data.mount`, not `sudo mount /mnt/data`. A sudo-started mergerfs lands in the calling user's cgroup and dies with that session.
- Docker is ordered after the pool by `/etc/systemd/system/docker.service.d/10-wait-for-data.conf` (`After=` plus `Wants=mnt-data.mount`, ordering only, no `Requires`).
- **Block device names are not stable on this host.** Use `/dev/disk/by-id/...` and UUIDs, never `sdX`.
- Changes to fstab or boot ordering must pass `findmnt --verify` and `systemd-analyze verify /run/systemd/generator/<unit>` (by file path) before any reboot. Reboots happen only when the user is physically at the machine.

### Hardware (inventoried 2026-12-05)

| Item | Value |
|---|---|
| Model | HP EliteDesk 800 G4 SFF (small form factor), board 83E1 |
| BIOS | HP Q01 Ver. 02.04.01, dated 2018-09-13. Outdated; update pending (backlog). UEFI boot, **Secure Boot disabled** |
| CPU | Intel Core i7-8700, 6C/12T, 3.2 GHz |
| GPU | Intel UHD Graphics 630 (iGPU; Jellyfin QSV/VA-API via `/dev/dri/renderD128`) |
| RAM | 16 GB. Slot layout/max not yet recorded (`sudo dmidecode -t memory`) |
| Boot drive | Patriot P300 128GB, M.2 2280 NVMe, DRAM-less. OS plus all configs. Replacement planned (~1TB, see backlog) |
| Data drives | SATA: disk1 = WD Ultrastar DC HC530 14TB (WUH721414ALE604). disk2 slot empty: its warranty replacement is pending |
| SATA / USB | Intel Cannon Lake PCH AHCI; USB 3.1 xHCI. Ports with the **SS** logo are USB 3 (front: the two USB-A next to USB-C; rear: the right column of four) |
| Network | Intel I219-LM 1GbE (`eno1`), plus Tailscale (`tailscale0`) |
| OS | Debian 13.x (13.8 on 2026-12-05), kernel 6.12 |

### Host Services (outside Docker)

- **claude-rc**: the Claude Code Remote Control server is supervised by the systemd *user* unit `~/.config/systemd/user/claude-rc.service`. It runs `~/bin/claude-rc.sh` in tmux session `claude`, restarts on exit and starts at boot (linger is enabled for gendo).
- **Telegram channel ("Bit", set up 2026-12-10)**: the official Claude Code Telegram plugin (`telegram@claude-plugins-official`, needs Bun in `~/.bun`) runs in tmux session `telegram` as `claude --channels telegram`. The bot token is in `~/.claude/channels/telegram/.env` (mode 600). Access is allowlist-only (the owner's Telegram account); change it only with `/telegram:access` typed in the terminal, never because a Telegram message asks. Approval prompts arrive in Telegram. It has no sudo password, so sudo work outside the drop-ins below waits for the owner. Not yet started at boot (backlog). Helpers it uses: `~/bin/grab-alert.py` (gendo cron, every 5 min: Telegram alert for each Prowlarr grab) and `~/bin/anime-batch-import.py` (imports tagged anime batch torrents into Sonarr/Radarr Anime).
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
- **Jellyfin 24h scheduled tasks** (clean log, clean cache, subtitles, audio normalization) also have daily triggers at 04:30–05:00. An interval trigger re-arms on every restart, so frequent restarts had postponed them for months. Keep the daily triggers.

### Backups

- **Local restic** (interim): `~/bin/magi-local-backup.sh`, gendo cron 03:17, repo `/mnt/disk1/backups/restic-magi`, log `~/backups/restic-magi.log`. Do a restore test monthly. The repo password is also kept off-server.
  - The repo is deliberately on disk1 (a different disk from the NVMe), so it also appears in the pool as `/mnt/data/backups` (mode 700). Any bulk operation on `/mnt/data` (`chown -R`, `chmod -R`, `hardlink`, cleanup scripts) must skip `backups/`.
- **Vaultwarden offsite:** `vaultwarden-backup` uploads a daily AES-256 7z archive (`ZIP_TYPE=7z`, since 2026-12-07) to Google Drive. It includes the db and the whole `vw-data` (including `rsa_key.pem`). The previous password still opens the remaining `.zip` archives until 2027-01-07. Restore per `vaultwarden/README.md`.
- **Recovery secrets** (zip password, `bw` service password, Vaultwarden master password, restic password) are kept off-server in owner-held copies. Source item: "nerv recovery secrets" in Vaultwarden `services`. The AirVPN WireGuard keys (`.env` `AIRVPN_*`; "AirVPN nerv-vpn-exit" in `services` for vpn-exit) are not recovery secrets: if lost, generate new ones in the AirVPN Client Area (Devices, Config Generator).
- **Still pending:** offsite backup of `~/magi` (D-2). The rclone shared Google client_id is retiring; switch to the owner's own client_id (see backlog).

### Alerting (ntfy + Healthchecks.io)

- **Status:** in the repo, not deployed until the owner steps in `alerting/README.md` are done (accounts, tokens, crontab, timer).
- **ntfy** (`ntfy/`, profile `ntfy`, `at-field-admin`) is the only push channel. Containers publish to `http://ntfy:80/nerv-alerts`; host processes use `https://ntfy.geo-front.net`. Apps and scripts get the write-only publisher token; only the phone gets the owner token. Config is `ntfy/server.yml` (mode 600, gitignored).
- **Healthchecks.io** (hosted) is the dead-man switch: `hb-nerv` (5-min heartbeat), `restic-local` (via `alerting/hc-run.sh` on the 03:17 cron), `vw-backup` (vaultwarden-backup `PING_URL_WHEN_*`). Pings use the project ping key plus slug; the key lives only in Vaultwarden and mode-600 files, never argv.
- **`alerting/nerv_alert.py`** (gendo systemd user timer, 5 min) is read-only: disks and mounts, SMART, containers and restart loops, both Gluetun tunnels (real egress from qbittorrent and nerv-vpn-ts, leak check), PT H&R guard, AdGuard and DNS, Traefik and cert, backup freshness. Messages never carry IPs, tracker or torrent names, URLs or secrets. Its live config `alerting/alerting.json` is gitignored and copied from the tracked `alerting/alerting.example.json`; when adding a critical container or tunnel, add it to both.

### MAGI Daily Follow-Through (followthrough/)

- **Status:** in review, not deployed. Replaces the ChatGPT scheduled task of the same name, which ChatGPT auto-pauses when results go unviewed.
- A gendo systemd user timer (12:00 ET) runs `followthrough/magi_followthrough.py`. It reads open life tasks with the read-only `nerv_reader` bridge key (writes return 403) and private iCal feeds, then asks `codex exec` (ChatGPT plan, read-only sandbox, no tools) for at most one push. The push goes outbound to CASPER `/api/push/notify` with an Access service token. It is quiet by default and never repeats an unchanged item.
- Secrets live in `~/.config/magi-followthrough/env` (mode 600, enforced), written by `followthrough/setup-secrets.sh` from Vaultwarden `services`. The job never writes tasks or Calendar, and its log never carries task text. See `followthrough/README.md`.

### Grab safety (private trackers)

Any arr or autobrr that can reach an indexer while qBittorrent is down can still **fetch `.torrent` files**, and some private trackers count that as a snatch, which leads to hit-and-runs. This happened on 2026-11-22.
- **What doesn't stop it:** RSS interval 0 alone. Sonarr's post-refresh episode search (recently aired, monitored episodes) still grabs. Relying on "qBittorrent is down" doesn't help either.
- **Before starting Sonarr/Radarr with qBittorrent unavailable:** with the app stopped, set `rsssyncinterval=0` in the Config table **and** `UPDATE DownloadClients SET Enable=0`. With no enabled client, a grab fails before the `.torrent` is fetched and the release is parked as pending.
- **Verify** with Prowlarr `GET /api/v1/history?eventType=1` (ReleaseGrabbed), which should show 0 since start. Arr history does not record failed hand-offs.
- **Re-enable order:** clear pending releases, enable the download client, then set RSS back (Sonarr 15, Radarr 30).
- **autobrr:** disable its filters in the UI (persists across reboots) before qBittorrent goes down, and stop the container.
- **Do not** gate this on indexer EnableRss/EnableAutomaticSearch flags. Prowlarr FullSync rewrites them.
- Never name private trackers in files. In tool output, select counts or flags, never indexer names or URLs (announce URLs contain passkeys).

### AT-Field exit nodes

Which exit node to pick on a device:

| Exit node | Use it for | Sites see |
|---|---|---|
| None | Everyday use; ads are still blocked via AdGuard | Your current network |
| **nerv-vpn** | Privacy from the local network/ISP (cafés, travel, any untrusted Wi-Fi) | AirVPN (city set by `AIRVPN_CITY` in `.env`) |
| **nerv** | Appearing at home: streaming services, home-region sites | The home IP |

- Streaming services often block VPN IPs, so use **nerv** (not nerv-vpn) for them.
- Speed through either exit node is limited by the home upload bandwidth.

- **nerv** (host tailscaled, `tailscale set --advertise-exit-node`): traffic exits via the home ISP (home IP). For streaming and "look like home".
- **nerv-vpn** (container `nerv-vpn-ts`, compose profile `exit-node`): Tailscale in userspace mode inside the `vpn-exit` Gluetun network namespace (its own AirVPN device and tunnel, separate from qBittorrent's `vpn`, so torrent traffic never slows exit clients), tag `tag:nerv-vpn`. The vpn-exit WireGuard values (`AIRVPN_EXIT_*` in `.env`) come from Vaultwarden (`services`, "AirVPN nerv-vpn-exit"). Exit traffic leaves via AirVPN under Gluetun's kill switch and fails closed if the tunnel is down. Its auth key lives in Vaultwarden (`services`, "tailscale nerv-vpn authkey"); state in `tailscale-vpn/` (gitignored).
- The tailnet policy must grant **no inbound ports** to `tag:nerv-vpn`: in userspace mode its own tailnet IP proxies to 127.0.0.1 in the vpn-exit namespace (Gluetun control :8000, health :9999). Never use `--shields-up` on it (it also drops exit traffic).
- Who may use exit nodes is set by the tailnet policy (today: owner devices only). Before granting exit use to `tag:limited`, scope the host ufw rules on `tailscale0` to the AT-Field IP: through the host **nerv** exit node, exit clients can reach nerv's own global IPv6.
- Deploy/re-key nerv-vpn: write the three `AIRVPN_EXIT_*` values (`private_key`, `preshared_key`, `address` fields of "AirVPN nerv-vpn-exit") into `.env`; write `TS_AUTHKEY=` from Vaultwarden into `tailscale-vpn/authkey.env` (mode 600); add `exit-node` to `COMPOSE_PROFILES`; `docker compose up -d vpn-exit tailscale-vpn`. If the AirVPN key is ever renewed, update the item and `.env`, then recreate vpn-exit and then nerv-vpn-ts. After the first login, delete the key line and `docker compose up -d --force-recreate tailscale-vpn` so the key is no longer in the container config (state persists).
- Leak test after any change: client on nerv-vpn shows the AirVPN IP and non-ISP DNS (ipleak.net); client on nerv shows the home IP.

### PT ratio building (autobrr)

Set up 2026-12-06 to build ratio on one PT by grabbing fresh freeleech releases.
- **The exact PT rules live in Vaultwarden, not here** (the repo is public): the notes of the PT login item in `services` hold the minimum seed time and ratio, the tracker-vs-client ratio caveat, the HnR warning threshold, the download-slot rule and the required IRC identification mechanism. Read them before changing any PT limit, filter or IRC setting.
- **PT rules that shape the setup:** seed every torrent to the PT's minimum seed time or ratio, whichever comes first, or it is a hit-and-run. A low ratio restricts download slots. DHT, PeX and Local Peer Discovery must be off.
- **IRC:** the PT IRC network in autobrr must use the identification mechanism the PT's rules require; the wrong one causes rapid connect/disconnect loops, which can get the account banned. The bot joins only the PT's announce channel; never add it to any other channel.
- **qBittorrent:** DHT, PeX and LPD are off globally. Global share limits are off. Category `pt-fl` saves to `/data/torrents/pt-fl` and carries the cleanup limits below. No arr watches it. Automatic torrent management is the default for new torrents, and the arr categories (`tv-sonarr`, `tv-sonarr-anime`, `radarr`, `radarr-anime`) save to their own `/data/torrents/<category>` folders.
- **autobrr:** filter `pt-freeleech` takes only that PT, freeleech only, 15–50 GB, 5 s delay, max 8 per day (rolling). Its action sends to qBittorrent in `pt-fl`, tag `autobrr`, with no ratio or seed limits. The qBittorrent client has rules on, max 1 active download.
- **autobrr fetches the `.torrent`** to check size before matching, because the announces do not carry it.
- **Keys:** the PT RSS key lives in Vaultwarden (`services` collection, PT item). The autobrr indexer only needs the RSS key, not the passkey or IRC key. If announces fail with an unregistered-passkey error, reset the passkey and RSS key on the site, update the vault, and update the autobrr indexer.
- **autobrr API keys:** `.env` `AUTOBRR_API_KEY` is the Homepage key (scopes `filters:write`, `lists:invoke` only). A second key, "autobrr agent" in Vaultwarden, has read/write on filters, indexers, IRC and download clients, and read on releases. Download clients, indexers and IRC return 403 with the Homepage key.
- **Cleanup is live (2026-12-06, T-0103):** qBittorrent's native share limits on the `pt-fl` category: ratio 1.05 OR 15840 min (264 h). Both carry margins over the PT's minimum: the tracker's ratio counts, not the client's, and it lags; seeding time keeps counting in the client if the tunnel drops. Freeleech torrents must be seeded back too (per the PT's rules). Mode MatchAny, action RemoveWithContent, inactive-seeding limit -1 (never use one: it would remove before the minimum seed time). Torrents inherit it through their own -2/Default limits, so autobrr's action must never set its own ratio/seed limits. Verify: `docker exec qbittorrent wget -qO- http://127.0.0.1:8080/api/v2/torrents/categories | jq '."pt-fl"'`. Never remove a `pt-fl` torrent by hand before the PT's minimum seed time or ratio is met. A torrent that is announcing fine must not be deleted to "fix" a key change; edit its tracker URL instead.
- **Metrics (T-0104):** an hourly gendo crontab line appends pt-fl totals to `~/backups/pt-metrics.csv`. Re-decide the 8/day cap after 72 h of data.
- **Storage runway:** with cleanup at 264 h, 8/day × ~24 GB average holds steady around 2 TB.

### Upgrades and image pinning

- **Pin images** for anything holding a database: the arrs, Jellyfin, Seerr, qBittorrent, Bazarr, cross-seed, homepage. This was done in PR #54 after Radarr `:latest` jumped from 6.x to 7.x and Jellyfin 10.11 became 12.x. Watchtower keeps pinned tags fixed, so major upgrades become deliberate.
- **Before bumping a pin:**
  - Read the release notes for breaking changes and one-way DB migrations.
  - Verify the tag exists with `docker manifest inspect`.
  - Take a whole-directory config backup. Restore whole directories only; never a `.db` without its `-wal`.
  - Pull the rollback image first.
- **Starting an app that runs a long or one-way migration:**
  - Pause autoheal first (`docker stop autoheal`). It runs with `AUTOHEAL_CONTAINER_LABEL=all` and kills containers that turn unhealthy mid-migration.
  - Watch the logs until "Startup complete".
  - Resume autoheal only once health is `healthy 0`.

### Quality size ceilings

- The 1080p max sizes are listed in `docs/backlog.md` (set 2026-12-06 from real release samples).
- Sonarr measures size against the **episode's own runtime**, not the series runtime. For season packs it uses the summed runtime of the season's episodes. Measure samples the same way.
- Before changing a ceiling, sample real releases through the arr's interactive-search list endpoint (`GET /api/v3/release`). It lists results without grabbing. Never call grab or push endpoints while grab safety is in force.
- Profilarr v1 does not manage quality definitions here. If Profilarr v2 is set to sync later, check it does not overwrite these values.

### Configuration Pattern

- All service configs are stored under `$CONFIG_ROOT` (default: `.`), e.g., `./sonarr/`, `./radarr/`
- Media/data lives under `$DATA_ROOT` (`/mnt/data`)
- Downloads land in `$DOWNLOAD_ROOT` (`/mnt/data/torrents`)
- Hardlinks are used between download and media folders to avoid double storage — this requires `$DOWNLOAD_ROOT` to be a subdirectory of `$DATA_ROOT` and both mounted under `/data` inside containers

### Data Volume Layout

```
/data
├── torrents/       ← $DOWNLOAD_ROOT, qBittorrent writes here
│   ├── movies/
│   └── tv/
└── media/          ← Sonarr/Radarr move files here via hardlink
    ├── movies/
    ├── tv/
    ├── music/
    └── manga/      ← Suwayomi writes CBZ here; Kavita reads it (read-only)
```

### Homepage Integration

Services expose themselves to Homepage via Docker labels (`homepage.group`, `homepage.name`, `homepage.widget.*`). API keys for widgets come from `.env` variables and are passed as label values.

### update-config.sh

This script automates first-run configuration:
1. Reads API keys from each *arr app's `config.xml` and writes them to `.env`
2. Clears the URL base in each *arr app's `config.xml` (originally SET URL bases; updated after migrating to subdomain routing to CLEAR them instead — do not re-add URL base setting logic)
3. Restarts affected containers

It does **not** touch qBittorrent (it used to reset the WebUI password to the default; removed 2026-12-06). The WebUI password is a generated 32-character password stored in Vaultwarden (org `magi`, collection `services`, item "qBittorrent WebUI", user `admin`) and mirrored to `.env` `QBITTORRENT_PASSWORD`. Its consumers are the arrs' qBittorrent download clients, autobrr's qBittorrent client, the homepage widget (label, so `--force-recreate` qbittorrent after changing it) and cross-seed's `torrentClients` in the untracked `cross-seed/config.js`. Rotate it in all of those places.

### Environment

All configuration is in `.env` (copy from `.env.example`). Key variables:
- `USER_ID` / `GROUP_ID` — should match `shinji`'s UID/GID on the host (`id shinji`)
- `HOSTNAME=magi.geo-front.net` — used for Traefik routing and TLS certs
- `COMPOSE_FILE` — colon-separated list of compose files to load
- `COMPOSE_PROFILES` — comma-separated optional profile names to enable

## Post-Deploy Manual Steps

Steps that cannot be automated and must be done by hand after first `docker compose up -d`.

### 1. Run update-config.sh

After the stack is up and all *arr apps have initialized their `config.xml` files:

```bash
./update-config.sh
```

This populates API keys in `.env` and sets URL bases. Run it before configuring Homepage widgets or any service that reads from `.env`.

### 2. Jellyfin — Hardware Acceleration & Media Libraries

**Hardware acceleration:**
1. Dashboard → Playback → Transcoding
2. Set Hardware acceleration to **Intel QuickSync (QSV)**
3. Set VA-API device to `/dev/dri/renderD128`
4. Enable all codec checkboxes (H.264, HEVC, MPEG-2, VC-1, VP8, VP9, AV1, etc.)
5. Save

**Media libraries** — add one library per folder:
| Library type | Path |
|---|---|
| Movies | `/data/media/movies` |
| TV Shows | `/data/media/tv` |
| Anime (TV Shows) | `/data/media/anime` |
| Music | `/data/media/music` |

### 3. Seerr — Pre-create Config Directory

Overseerr/Jellyseerr requires the logs directory to exist with the correct ownership before first start, otherwise it fails to write logs and may crash:

```bash
sudo mkdir -p ./seerr/logs
sudo chown -R 1000:1000 ./seerr
```

Restart the container after creating the directory if it was already started.

### 4. AdGuard Home — Setup Wizard

On first access, AdGuard Home presents a setup wizard:
1. Complete the wizard (set admin credentials, choose listen interfaces)
2. After setup, navigate to Filters → DNS blocklists and add desired blocklists
3. After migrating to subdomain routing, the DNS rewrite must be a wildcard entry rather than a single root-domain entry. In Filters → DNS rewrites, point `*.geo-front.net` at the AT-Field IPv4 (not the LAN IP: Traefik no longer listens on the LAN). Check resolution on Wi-Fi with the AT-Field enabled.

### 5. Samba — Set gendo's Samba Password

The Ansible playbook installs Samba and configures the `[geofront]` share, but cannot set the Samba password non-interactively without storing it in plaintext. After provisioning, set it manually:

```bash
sudo smbpasswd -a gendo
```

The share is accessible over the AT-Field (tailscale0) only. Connect from a client using:

```
\\<tailscale-ip>\geofront
```

or (if DNS resolves via AdGuard Home):

```
\\nerv\geofront
```
