# Services, configuration and first-time setup

> Read when adding or configuring a service, or setting up from scratch. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## Compose File Structure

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

## Active Services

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

## Optional Services via Profiles

Some services in `docker-compose.yml` require enabling via `COMPOSE_PROFILES`:
`lidarr`, `sabnzbd`, `flaresolverr`, `calibre-web`, `suggestarr`, `cross-seed`, `cleanuparr`, `dozzle`, `kavita`, `suwayomi`

## Configuration Pattern

- All service configs are stored under `$CONFIG_ROOT` (default: `.`), e.g., `./sonarr/`, `./radarr/`
- Media/data lives under `$DATA_ROOT` (`/mnt/data`)
- Downloads land in `$DOWNLOAD_ROOT` (`/mnt/data/torrents`)
- Hardlinks are used between download and media folders to avoid double storage — this requires `$DOWNLOAD_ROOT` to be a subdirectory of `$DATA_ROOT` and both mounted under `/data` inside containers

## Homepage Integration

Services expose themselves to Homepage via Docker labels (`homepage.group`, `homepage.name`, `homepage.widget.*`). API keys for widgets come from `.env` variables and are passed as label values. Label values are visible to anyone who can run `docker inspect` or `docker compose config`. For a secret, put `{{HOMEPAGE_FILE_NAME}}` in the label, mount a mode-600 file into the homepage container and set `HOMEPAGE_FILE_NAME` to its path inside the container (Homepage substitutes `homepage.*` label values, confirmed in the v2.9.1 source; the docs say "any config"). Never use `HOMEPAGE_VAR_` for a secret: its value shows in `docker inspect homepage`. If the file is missing, Homepage drops every Docker-discovered service, so the mount uses `create_host_path: false`. The qBittorrent widget uses this pattern; the other widget API keys still sit in labels (follow-up).

## update-config.sh

This script automates first-run configuration:
1. Reads API keys from each *arr app's `config.xml` and writes them to `.env`
2. Clears the URL base in each *arr app's `config.xml` (originally SET URL bases; updated after migrating to subdomain routing to CLEAR them instead — do not re-add URL base setting logic)
3. Restarts affected containers

It does **not** touch qBittorrent (it used to reset the WebUI password to the default; removed 2026-12-06). The WebUI password is a generated 32-character password stored in Vaultwarden (org `magi`, collection `services`, item "qBittorrent WebUI", user `admin`) and mirrored to `.env` `QBITTORRENT_PASSWORD`. Its consumers are the arrs' qBittorrent download clients, autobrr's qBittorrent client, the homepage widget (since 2026-12-20 it reads the mode-600 file named by `.env` `HOMEPAGE_QBITTORRENT_PASSWORD_FILE`, written with no trailing newline, so rewrite that file and `--force-recreate` homepage; the label only holds `{{HOMEPAGE_FILE_QBITTORRENT_PASSWORD}}`) and cross-seed's `torrentClients` in the untracked `cross-seed/config.js`. Rotate it in all of those places.

## Environment

All configuration is in `.env` (copy from `.env.example`). Key variables:
- `USER_ID` / `GROUP_ID` — should match `shinji`'s UID/GID on the host (`id shinji`)
- `HOSTNAME=magi.geo-front.net` — used for Traefik routing and TLS certs
- `COMPOSE_FILE` — colon-separated list of compose files to load
- `COMPOSE_PROFILES` — comma-separated optional profile names to enable

## Post-Deploy Manual Steps

Steps that cannot be automated and must be done by hand after first `docker compose up -d`.

## 1. Run update-config.sh

After the stack is up and all *arr apps have initialized their `config.xml` files:

```bash
./update-config.sh
```

This populates API keys in `.env` and sets URL bases. Run it before configuring Homepage widgets or any service that reads from `.env`.

## 2. Jellyfin — Hardware Acceleration & Media Libraries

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

## 3. Seerr — Pre-create Config Directory

Overseerr/Jellyseerr requires the logs directory to exist with the correct ownership before first start, otherwise it fails to write logs and may crash:

```bash
sudo mkdir -p ./seerr/logs
sudo chown -R 1000:1000 ./seerr
```

Restart the container after creating the directory if it was already started.

## 4. AdGuard Home — Setup Wizard

On first access, AdGuard Home presents a setup wizard:
1. Complete the wizard (set admin credentials, choose listen interfaces)
2. After setup, navigate to Filters → DNS blocklists and add desired blocklists
3. After migrating to subdomain routing, the DNS rewrite must be a wildcard entry rather than a single root-domain entry. In Filters → DNS rewrites, point `*.geo-front.net` at the AT-Field IPv4 (not the LAN IP: Traefik no longer listens on the LAN). Check resolution on Wi-Fi with the AT-Field enabled.

## 5. Samba — Set gendo's Samba Password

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
