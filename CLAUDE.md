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
git add . && git commit -m "your message" && git push origin branch-name && gh pr create --base master --head branch-name --title "your title" && gh pr comment --body "@claude review"
```
After creating the PR, poll until the GitHub Claude bot finishes its review:

while true; do
  COMMENT=$(gh pr view <PR_NUMBER> --json comments --jq '.comments[-1].body')
  if echo "$COMMENT" | grep -q "Claude finished"; then
    echo "Review complete:"
    echo "$COMMENT"
    echo "--- Stopping. ---"
    break
  fi
  sleep 30
done

After the loop breaks, stop completely. Print the review comment, list each issue as a numbered item, and wait for the user to tell you which ones to fix before doing anything. Address any issues, force push, then merge:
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

**Secret scanning**: gitleaks runs on every PR. Before editing `.gitleaks.toml` or its workflow, read [docs/nerv/secret-scanning.md](docs/nerv/secret-scanning.md): a too-broad allowlist fails silently, and the version pins must stay.

## Deployment Context

- **Host**: HP EliteDesk 800 G4 **SFF**, i7-8700, 16GB RAM, headless Debian. Full inventory: `docs/nerv/storage-hardware.md`.
- **Machine hostname**: `nerv` (prompt: `shinji@nerv:~$`)
- **Stack name**: `magi`
- **Domain**: `geo-front.net`
- **Remote access**: Tailscale, referred to as the **AT-Field** in comments and docs (service names resolve to the AT-Field IPv4 on and off home Wi-Fi)
- **Users**: `shinji` (standard, runs services), `gendo` (admin/sudo)
- **Storage**: 2×14TB drives pooled with `mergerfs` (`category.create=pfrd`), **no parity** by choice; mounted at `/mnt/data`. As of 2026-12-05 the pool runs on disk1 only. disk2 failed SMART and a warranty replacement is pending. See Storage below and `docs/nerv/storage-hardware.md`.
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

## Read the matching file first

The details live in `docs/nerv/`. **Before you change anything in one of these areas, read its file in full.** The short rules below always apply, but they are not the whole story. For a question, read the file only if you need it.

| Area | File |
|---|---|
| Traefik, DNS, AdGuard, AT-Field, exit nodes, VPN tunnels, published ports | [docs/nerv/networking.md](docs/nerv/networking.md) |
| Disks, mounts, fstab, boot order, bulk file operations, hardware | [docs/nerv/storage-hardware.md](docs/nerv/storage-hardware.md) |
| systemd, cron, sudoers, backups, Vaultwarden service secrets, alerting, follow-through | [docs/nerv/host-services.md](docs/nerv/host-services.md) |
| autobrr, qBittorrent limits and categories, PT rules, quality sizes | [docs/nerv/torrents.md](docs/nerv/torrents.md) |
| Image tags and upgrades | [docs/nerv/images.md](docs/nerv/images.md), then [docs/playbooks/UPGRADE_IMAGES.md](docs/playbooks/UPGRADE_IMAGES.md) |
| Service list and URLs, compose layout, `.env`, Homepage labels, first-time setup | [docs/nerv/setup.md](docs/nerv/setup.md) |
| Secret scanning | [docs/nerv/secret-scanning.md](docs/nerv/secret-scanning.md) |

When you learn something new about an area, add it to its file, not here. Add to this file only what every session must know.

## Rules that always apply

### Networking

- Web access is AT-Field only, even on home Wi-Fi. Never publish a port on 0.0.0.0 or the LAN without the owner's decision: Docker bypasses ufw.
- Containers talk to each other by Docker DNS name (`http://sonarr:8989`), never by `*.geo-front.net`. Anything that talks to qBittorrent uses `http://vpn:8080`.
- **Never `docker restart vpn` on its own.** Restart vpn, wait for healthy, then restart qbittorrent. The same goes for vpn-exit, then nerv-vpn-ts. Never run a blanket `docker restart $(docker ps -q)`.
- Changing `nerv`'s IPAM needs a whole-project `docker compose down`/`up -d`.
- nerv runs `tailscale set --accept-dns=false`. If nerv is down, tailnet devices lose DNS, so warn the owner before planned maintenance.

### AT-Field exit nodes

- Never use `--shields-up` on nerv-vpn, and grant no inbound ports to `tag:nerv-vpn`. Run the leak test after any change.

### Storage

- The pool has no parity and holds only re-downloadable media. Irreplaceable data does not belong on it.
- mergerfs `category.create` stays `pfrd` or `mfs`, never `ep*`: hardlinks between `torrents/` and `media/` depend on it. Never add `nofail` to the mergerfs fstab line.
- Start the pool with `sudo systemctl start mnt-data.mount`, not `sudo mount`.
- Use `/dev/disk/by-id/...` or UUIDs, never `sdX`.
- Bulk operations on `/mnt/data` (`chown -R`, `chmod -R`, `hardlink`, cleanup) must skip `backups/`.
- Reboots happen only when the user is physically at the machine.

### Host Services (outside Docker)

- gendo has narrow NOPASSWD sudo (storage commands only); anything else needs the user's password.
- Service secrets live in Vaultwarden (org `magi`, collection `services`). Never print values or pass them in argv; use mode-600 files. New secret files are mode 600.

### Grab safety (private trackers)

Any arr or autobrr that can reach an indexer while qBittorrent is down can still **fetch `.torrent` files**, and some private trackers count that as a snatch, which leads to hit-and-runs. This happened on 2026-11-22.
- **What doesn't stop it:** RSS interval 0 alone. Sonarr's post-refresh episode search (recently aired, monitored episodes) still grabs. Relying on "qBittorrent is down" doesn't help either.
- **Before starting Sonarr/Radarr with qBittorrent unavailable:** with the app stopped, set `rsssyncinterval=0` in the Config table **and** `UPDATE DownloadClients SET Enable=0`. With no enabled client, a grab fails before the `.torrent` is fetched and the release is parked as pending.
- **Verify** with Prowlarr `GET /api/v1/history?eventType=1` (ReleaseGrabbed), which should show 0 since start. Arr history does not record failed hand-offs.
- **Re-enable order:** clear pending releases, enable the download client, then set RSS back (Sonarr 15, Radarr 30).
- **autobrr:** disable its filters in the UI (persists across reboots) before qBittorrent goes down, and stop the container.
- **Do not** gate this on indexer EnableRss/EnableAutomaticSearch flags. Prowlarr FullSync rewrites them.
- Never name private trackers in files. In tool output, select counts or flags, never indexer names or URLs (announce URLs contain passkeys).

### PT ratio building (autobrr)

- The exact PT rules are in Vaultwarden, not in this public repo. Read them before changing any PT limit, filter or IRC setting.
- Never remove a `pt-fl` torrent by hand before the PT's minimum seed time or ratio is met. DHT, PeX and LPD stay off.
- autobrr's action must never set its own ratio or seed limits, and `pt-fl` must never get an inactive-seeding limit.

### Upgrades and image pinning

- Images that hold a database are pinned. Before a bump: release notes, `docker manifest inspect`, a whole-directory config backup, and the rollback image pulled.
- Restore whole directories only, never a `.db` without its `-wal`. Stop autoheal during long migrations.

### Compose and config

- Hardware-specific changes go in `docker-compose.override.yml`, never `docker-compose.yml`.
- Configs live under `$CONFIG_ROOT` (`~/magi`), data under `$DATA_ROOT` (`/mnt/data`), downloads in `$DOWNLOAD_ROOT` (`/mnt/data/torrents`). `$DOWNLOAD_ROOT` must stay inside `$DATA_ROOT`, or hardlinks break.
- `update-config.sh` clears URL bases. Do not re-add URL base setting logic.
