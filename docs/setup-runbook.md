# MAGI Setup Runbook

## Phase 1: Server Bootstrap (Manual, One-Time)

> **Ansible alternative:** steps 1.2 to 1.7 are also automated by the playbook in `ansible/` (see `ansible/README.md`). On a **fresh install**, set `system_dist_upgrade: true` in `ansible/group_vars/all/vars.yml` for the first run so the system role does a full `apt dist-upgrade`, then set it back to `false`. Keep it `false` for any re-run against the running host: a docker-ce upgrade would restart every container at once.

### 1.1 Debian Install
- Install Debian Bookworm headless on target machine
- During install: create user gendo, set root password
- Boot into fresh system

### 1.2 Initial System Config (as root)
```bash
su -
apt install curl sudo git htop ufw ca-certificates -y
usermod -aG sudo gendo
usermod -aG docker gendo  # after docker install
timedatectl set-timezone America/New_York
exit
```

### 1.3 Tailscale Install
```bash
curl -fsSL https://tailscale.com/install.sh | sh
tailscale up
# Authenticate via URL shown
tailscale ip  # note the 100.x.x.x IP
```

### 1.4 SSH Hardening (lock to Tailscale only)
```bash
sudo nano /etc/ssh/sshd_config
# Add: ListenAddress <tailscale-ip>
sudo systemctl restart sshd
# Verify SSH works via Tailscale IP before closing current session
sudo ufw allow in on tailscale0 to any port 22
sudo ufw enable
```

### 1.5 Drive Setup

The data drives are pooled with mergerfs at `/mnt/data`. There is **no parity** (no SnapRAID): the pool holds only re-downloadable media, so a failed drive means re-downloading what was on it. That is a deliberate choice (2026-12).

Hardlinks between `torrents/` and `media/` work across a multi-disk pool **only** because the create policy is non-path-preserving (`category.create=pfrd`). With it, mergerfs runs `link()`/`rename()` on the source file's disk and clones the target directory path there. Any `ep*` policy (epmfs, epff, ... — **Debian's default is epmfs**) breaks this with "Invalid cross-device link".

**Block device names (`sda`, `sdb`) are not stable on this host.** They have swapped after a hardware move and after a drive removal. Always address drives by `/dev/disk/by-id/ata-<model>_<serial>` and filesystems by UUID.

#### 1.5.1 Test each new drive before use
```bash
D=/dev/disk/by-id/ata-<model>_<serial>
sudo smartctl -x $D > ~/<serial>-smart-$(date +%F).txt   # baseline, keep for warranty claims
sudo smartctl -t long $D                                 # ~24h for 14TB
sudo smartctl -l selftest $D                             # judge by the log entry, not the estimate
```
Pass only if the long test shows "Completed without error" and attributes 5, 7, 197 and 198 are 0.
- **Refurbished drives:** these can arrive with reset SMART counters. Check the self-test log and `smartctl -l error` for history from a previous life.
- **Failure example:** a drive with attribute 7 FAILING_NOW also made the HP BIOS halt at POST with error 301.

#### 1.5.2 Partition and format (by-id paths only)
```bash
D=/dev/disk/by-id/ata-<model>_<serial>
sudo wipefs -n $D                 # inspect; if signatures exist and the disk is meant to be wiped: sudo wipefs -a $D
sudo parted -s $D mklabel gpt mkpart diskN ext4 0% 100%
udevadm settle
sudo wipefs -n $D-part1           # stale superblock? sudo wipefs -a $D-part1
sudo mkfs.ext4 -m 0 -T largefile -L diskN $D-part1
sudo blkid $D-part1               # note the UUID
```

#### 1.5.3 Protect the empty mountpoints
Do this before anything is mounted on them. If a mount is ever missing, writes fail with "Operation not permitted" instead of filling the boot drive.
```bash
sudo mkdir -p /mnt/disk1 /mnt/disk2 /mnt/data      # must be empty and unmounted
sudo chattr +i /mnt/disk1 /mnt/disk2 /mnt/data
lsattr -d /mnt/disk1 /mnt/disk2 /mnt/data          # expect ----i---------e-------
```

#### 1.5.4 fstab
```
# Data drives: nofail so a missing drive never hangs boot
UUID=<disk1-uuid>  /mnt/disk1  ext4  defaults,nofail,x-systemd.device-timeout=30s  0  2
UUID=<disk2-uuid>  /mnt/disk2  ext4  defaults,nofail,x-systemd.device-timeout=30s  0  2

# mergerfs pool. category.create MUST stay non-path-preserving (pfrd or mfs).
# Any ep* policy (epmfs, epff, etc.) breaks hardlinks. Debian's default IS epmfs.
/mnt/disk1:/mnt/disk2  /mnt/data  mergerfs  cache.files=off,category.create=pfrd,func.getattr=newest,dropcacheonclose=false,minfreespace=100G,moveonenospc=true,branches-mount-timeout=30,fsname=mergerfs,x-systemd.wanted-by=local-fs.target,x-systemd.requires-mounts-for=/mnt/disk1,x-systemd.requires-mounts-for=/mnt/disk2  0  0
```
Why the pool line has no `nofail`:
- **mergerfs rejects it.** mount(8) passes `nofail` through to `/sbin/mount.mergerfs`, and mergerfs 2.40.2 fails with ``fuse: unknown option `nofail'``.
- **`x-systemd.wanted-by=local-fs.target` gives the same boot behaviour.** systemd.mount(5) documents it as wanted, not required, and not ordered before local-fs.target. The `x-*` options never reach mergerfs.
- **Do not simply delete `nofail`.** local-fs.target would then *require* the pool, and a missing disk would drop the headless box into emergency mode.
- **`allow_other` and `use_ino` aren't needed.** mergerfs ≥2.35 sets `allow_other` itself when mounted as root, and `use_ino` is deprecated.

Apply and verify:
```bash
sudo cp -p /etc/fstab /etc/fstab.bak-$(date +%F)
sudo findmnt --verify --verbose        # 0 errors; mergerfs "unsupported by kernel"/"unreachable source" warnings are expected
sudo systemctl daemon-reload
systemd-analyze verify /run/systemd/generator/mnt-data.mount   # by FILE PATH; by bare name it reports "not found"
sudo mount /mnt/disk1 && sudo mount /mnt/disk2
sudo systemctl start mnt-data.mount    # not `sudo mount /mnt/data` (see below)
sudo chown 1000:1000 /mnt/disk1 /mnt/disk2
getfattr --only-values -n user.mergerfs.category.create /mnt/data/.mergerfs   # must print pfrd
cat /proc/$(pgrep -x mergerfs)/cgroup                                          # expect system.slice/mnt-data.mount
```
Start the pool through systemd, not `mount`, for this reason:
- **The problem:** `sudo mount /mnt/data` from a login or tmux session starts the mergerfs daemon inside that user's cgroup, because sudo's PAM stack has no pam_systemd.
- **The symptom:** when that session or the user manager stops, mergerfs is killed and `/mnt/data` returns "Transport endpoint is not connected". See the backlog known issue "mergerfs mount drops if user sessions terminated abruptly".
- **The fix:** `systemctl start mnt-data.mount` keeps the daemon in the unit's own cgroup. At boot, systemd mounts it correctly anyway.

#### 1.5.5 Docker must wait for the pool
`/etc/systemd/system/docker.service.d/10-wait-for-data.conf`:
```
[Unit]
After=mnt-data.mount
Wants=mnt-data.mount
```
```bash
sudo install -d -m 755 /etc/systemd/system/docker.service.d
sudo install -m 644 10-wait-for-data.conf /etc/systemd/system/docker.service.d/
sudo systemctl daemon-reload            # takes effect at the next boot
systemctl show docker -p After -p DropInPaths
```
- **Why it's needed:** the pool is not ordered before local-fs.target (see above). Without this drop-in, Docker can start first, and a container started then binds the empty underlying `/mnt/data` and keeps seeing it empty after mergerfs mounts.
- **Ordering only, on purpose:** no `Requires=` or `RequiresMountsFor=`. A failed pool delays Docker by at most ~60 s and never stops Traefik, AdGuard or Vaultwarden.
- **How to check after a reboot:** `systemctl show mnt-data.mount -p ActiveEnterTimestampMonotonic` must be lower than `systemctl show docker -p InactiveExitTimestampMonotonic`. Or run `sudo journalctl -b -o short-monotonic -u mnt-data.mount -u docker.service`.

#### 1.5.6 Proof tests (run before putting data on a new or changed pool)
| Test | What | Pass |
|---|---|---|
| T1 | On the host, `ln` through `/mnt/data` from `torrents/` to a `media/` dir that exists only on the other disk | link succeeds; on the source disk, links=2, same inode |
| T2 | Container with ONE bind `-v /mnt/data:/data` does the same `ln` | succeeds. An immediate in-container `stat` can show a stale link count because of mergerfs `cache.attr=1`; check the count on the disk itself |
| T3 | Container with TWO binds (`/data/torrents`, `/data/media`) | MUST fail with "Cross-device link" (alpine/musl wording; glibc says "Invalid cross-device link") |
| T4 | `mv` through the pool | same inode, file stays on the source disk |
| T5 | `umount /mnt/data`, then `touch /mnt/data/x` | "Operation not permitted" (immutable). Then `systemctl start mnt-data.mount` again |

#### 1.5.7 One disk failed or removed
1. Back up fstab.
2. Comment out the failed disk's line, with a dated note.
3. Change the mergerfs source to the remaining branch only (e.g. `/mnt/disk1`), and drop that disk's `x-systemd.requires-mounts-for`.
4. Verify, run `daemon-reload`, then `systemctl start mnt-data.mount`.

To add the replacement: test it (1.5.1), format it with the same label (1.5.2), restore its fstab line with the **new** UUID and the two-branch pool line, then re-run the proof tests.

### 1.6 Docker Install
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker gendo
# Log out and back in for group change to take effect
```

### 1.7 Samba Install
```bash
sudo apt install samba -y
# Add to /etc/samba/smb.conf:
# [geofront]
#    path = /mnt/data
#    browseable = yes
#    writeable = yes
#    valid users = gendo
sudo smbpasswd -a gendo  # set password interactively
sudo systemctl restart smbd
sudo ufw allow in on tailscale0 to any port 445
sudo ufw allow in on tailscale0 to any port 139
```

## Phase 2: Stack Bootstrap

### 2.1 Clone Repo and Configure .env
```bash
cd ~
git clone git@github.com:giovanndiv/magi.git
cd magi
cp .env.example .env
nano .env
```

Routing is subdomain-based — each service gets its own subdomain (e.g. `sonarr.geo-front.net`).
All service hostname variables are derived from `BASE_HOSTNAME`.

Key .env values to set:
- `USER_ID=1000`
- `GROUP_ID=1000`
- `TIMEZONE=America/New_York`
- `CONFIG_ROOT=.`
- `DATA_ROOT=/mnt/data`
- `DOWNLOAD_ROOT=/mnt/data/torrents`
- `HOSTNAME=magi.geo-front.net`
- `BASE_HOSTNAME=geo-front.net`
- `SONARR_HOSTNAME=sonarr.${BASE_HOSTNAME}`
- `SONARR_ANIME_HOSTNAME=sonarr-anime.${BASE_HOSTNAME}`
- `RADARR_HOSTNAME=radarr.${BASE_HOSTNAME}`
- `RADARR_ANIME_HOSTNAME=radarr-anime.${BASE_HOSTNAME}`
- `BAZARR_HOSTNAME=bazarr.${BASE_HOSTNAME}`
- `LIDARR_HOSTNAME=lidarr.${BASE_HOSTNAME}`
- `PROWLARR_HOSTNAME=prowlarr.${BASE_HOSTNAME}`
- `QBITTORRENT_HOSTNAME=qbittorrent.${BASE_HOSTNAME}`
- `JELLYFIN_HOSTNAME=jellyfin.${BASE_HOSTNAME}`
- `CLEANUPARR_HOSTNAME=cleanuparr.${BASE_HOSTNAME}`
- `CALIBRE_HOSTNAME=calibre.${BASE_HOSTNAME}`
- `SUGGESTARR_HOSTNAME=suggestarr.${BASE_HOSTNAME}`
- `AUTOBRR_HOSTNAME=autobrr.${BASE_HOSTNAME}`
- `VAULTWARDEN_HOSTNAME=vaultwarden.${BASE_HOSTNAME}`
- `LETS_ENCRYPT_EMAIL=your@email.com`
- `COMPOSE_FILE=docker-compose.yml:adguardhome/docker-compose.yml:docker-compose.override.yml`
- `COMPOSE_PROFILES=adguardhome,flaresolverr`
- `AIRVPN_PRIVATE_KEY=` (from AirVPN config generator)
- `AIRVPN_PRESHARED_KEY=` (from AirVPN config generator)
- `AIRVPN_ADDRESSES=` (IPv4 only from AirVPN config, e.g. 10.x.x.x/32)
- `AIRVPN_COUNTRY=United States`
- `AIRVPN_PORT=<airvpn-forwarded-port>` (forwarded port from AirVPN client area)

### 2.2 Create Required Directories
```bash
sudo mkdir -p /mnt/data/media/movies
sudo mkdir -p /mnt/data/media/tv
sudo mkdir -p /mnt/data/media/anime
sudo mkdir -p /mnt/data/media/music
sudo mkdir -p /mnt/data/torrents/tv-sonarr
sudo mkdir -p /mnt/data/torrents/tv-sonarr-anime
sudo mkdir -p /mnt/data/torrents/radarr
sudo mkdir -p /mnt/data/torrents/radarr-anime
sudo mkdir -p /mnt/data/torrents/ratio-building
sudo chown -R 1000:1000 /mnt/data/
sudo chown 1000:1000 /mnt/data/torrents/ratio-building
```

### 2.3 Pre-create seerr logs directory
```bash
mkdir -p ~/magi/seerr/logs
chown -R 1000:1000 ~/magi/seerr/
```

### 2.4 Bring Stack Up
```bash
cd ~/magi
docker compose up -d
docker compose ps  # verify all healthy
```

## Phase 3: Service Configuration (Manual, Post-Stack)

### 3.1 AdGuard Home
- Navigate to `http://<tailscale-ip>:3000`
- Complete setup wizard (set credentials, listen interfaces)
- Add DNS blocklists: AdGuard DNS filter, EasyList, EasyPrivacy
- Set DNS manually on each device to server LAN IP

### 3.2 Populate API Keys
```bash
cd ~/magi
./update-config.sh
grep "_API_KEY" .env  # verify keys populated
```
- Manually add to .env: `JELLYFIN_API_KEY` (from Jellyfin Dashboard > API Keys)
- Manually add to .env: `SEERR_API_KEY` (from Seerr Settings > General)

### 3.3 qBittorrent
- Navigate to `https://qbittorrent.geo-front.net`
- First login: qBittorrent (v4.6.2+) prints a temporary password for `admin` in `docker compose logs qbittorrent`
- Tools > Options > Web UI: set a generated password (32 characters). Store it in Vaultwarden (org `magi`, collection `services`, item "qBittorrent WebUI", user `admin`). Never keep the default; `update-config.sh` does not set it.
- Tools > Options > Downloads: set default save path to `/data/torrents`
- Tools > Options > Web UI: leave "Bypass authentication for clients in whitelisted IP subnets" **off** (the Docker subnet includes Traefik, so it would expose the API without a login). Localhost bypass may stay on as break-glass.
- Tools > Options > Connection: set listening port to <airvpn-forwarded-port> (AirVPN forwarded port)
- Mirror the password to `.env` `QBITTORRENT_PASSWORD`, then `docker compose up -d --force-recreate qbittorrent` so the homepage widget label picks it up (recreate qbittorrent only; never restart `vpn` on its own, see CLAUDE.md Networking)
- The same password goes into the arrs' download clients (§3.5), autobrr's qBittorrent client and cross-seed's `torrentClients` (`qbittorrent:http://admin:<url-encoded password>@vpn:8080` in `cross-seed/config.js`)

### 3.4 Prowlarr
- Navigate to `https://prowlarr.geo-front.net`
- Settings > Indexers: Add FlareSolverr proxy (host: `http://flaresolverr:8191`, tag: `flaresolverr`)
- Settings > Apps: Add Sonarr, Sonarr-anime, Radarr, Radarr-anime (Full Sync)
  - Sonarr: `http://sonarr:8989`, API key from .env, no tags
  - Sonarr-anime: `http://sonarr-anime:8990`, API key from .env, tag: `anime-tv`
  - Radarr: `http://radarr:7878`, API key from .env, no tags
  - Radarr-anime: `http://radarr-anime:7979`, API key from .env, tag: `anime-movie`
- Add indexers as needed (tag with `anime-tv` for Sonarr-anime routing, `anime-movie` for Radarr-anime routing)

### 3.5 Sonarr / Sonarr-anime / Radarr / Radarr-anime
For each instance:
- Settings > Download Clients > Add qBittorrent:
  - Host: `vpn`, Port: `8080`
  - Username: `admin`, Password: (qbit password)
  - Category: `tv-sonarr` / `tv-sonarr-anime` / `radarr` / `radarr-anime`
- Settings > Media Management > Root Folders:
  - Sonarr: `/data/media/tv`
  - Sonarr-anime: `/data/media/anime`
  - Radarr: `/data/media/movies`
  - Radarr-anime: `/data/media/movies`

### 3.6 Quality Profile Sync (Profilarr)
NOTE: Recyclarr has been replaced by Profilarr. Do not set up Recyclarr on new installs.

Profilarr uses the Dumpstarr database and has a web UI at https://profilarr.geo-front.net.
See backlog for full Profilarr setup steps.

Media naming is handled directly in each arr instance Settings → Media Management:
- Sonarr/Sonarr-anime: jellyfin-tvdb series folder format
- Radarr: jellyfin-tmdb movie folder format
- Radarr-anime: jellyfin-anime-tmdb movie folder format

### 3.7 Jellyfin
- Navigate to `https://jellyfin.geo-front.net`
- Complete setup wizard (create admin account)
- Dashboard > Playback > Transcoding: set Hardware Acceleration to Intel QuickSync/VAAPI, device `/dev/dri/renderD128`
- Add libraries: Movies (`/data/media/movies`), TV (`/data/media/tv`), Anime (`/data/media/anime`), Music (`/data/media/music`)
- Dashboard > API Keys: create key, add to .env as `JELLYFIN_API_KEY`

### 3.8 Bazarr
- Navigate to `https://bazarr.geo-front.net`
- Settings > Sonarr: enable, host=`sonarr`, port=`8989`, API key from .env
- Settings > Radarr: enable, host=`radarr`, port=`7878`, API key from .env
- Settings > Languages: create English profile with cutoff=English
- Settings > Languages: enable default profile for Series and Movies
- Settings > Providers: add OpenSubtitles.com with credentials
- Settings > Subtitles: enable Automatic Subtitles Synchronization

### 3.9 Daily VPN Restart Cron
Works around AirVPN WireGuard sessions stalling after long uptime. qBittorrent shares the vpn
container's network namespace and is not reattached when vpn restarts, so it must be restarted
after vpn is healthy. A plain `docker restart vpn` leaves qBittorrent offline until autoheal
catches it. The nerv-vpn exit node (`nerv-vpn-ts`, profile `exit-node`) has its own tunnel,
`vpn-exit`, and gets the same treatment five minutes later.
```bash
crontab -e
# Add (two lines):
0 4 * * * docker restart vpn && timeout 300 sh -c 'until [ "$(docker inspect -f "{{.State.Health.Status}}" vpn)" = healthy ]; do sleep 5; done' && docker restart qbittorrent
5 4 * * * if docker inspect vpn-exit >/dev/null 2>&1; then docker restart vpn-exit && timeout 300 sh -c 'until [ "$(docker inspect -f "{{.State.Health.Status}}" vpn-exit)" = healthy ]; do sleep 5; done' && docker restart nerv-vpn-ts; fi
```

### 3.10 Seerr
- Navigate to `https://seerr.geo-front.net`
- Complete setup wizard:
  - Connect Jellyfin using internal URL: `http://jellyfin`, port `8096`, no SSL
  - Scan libraries
  - Add Radarr: hostname=`radarr`, port=`7878`, quality profile=`HD Bluray + WEB`,
    root folder=`/data/media/movies`, external URL=`https://radarr.geo-front.net`
  - Add Radarr Anime: hostname=`radarr-anime`, port=`7979`, quality profile=`[Anime] Remux-1080p`,
    root folder=`/data/media/movies`, external URL=`https://radarr-anime.geo-front.net`
  - Add Sonarr: hostname=`sonarr`, port=`8989`, quality profile=`WEB-1080p`,
    root folder=`/data/media/tv`, season folders=enabled,
    external URL=`https://sonarr.geo-front.net`
  - Add Sonarr Anime: hostname=`sonarr-anime`, port=`8990`, quality profile=`[Anime] Remux-1080p`,
    root folder=`/data/media/anime`, series type=Anime, season folders=enabled,
    external URL=`https://sonarr-anime.geo-front.net`
- Settings > General: copy API key, add to .env as `SEERR_API_KEY`, restart homepage
- Settings > General: set Application URL to `https://seerr.geo-front.net`

### 3.11 AdGuard DNS Wildcard Rewrite
- Navigate to AdGuard → Filters → DNS Rewrites
- Rewrite `*.geo-front.net` → the server’s AT-Field IPv4 (never the LAN IP: Traefik listens only on the AT-Field). Keeping a local rewrite means names still resolve during a WAN or upstream DNS outage.
- Follow [AT-Field deployment and acceptance](playbooks/AT_FIELD_WEB_ACCESS.md) for access on home Wi-Fi and remote networks.

### 3.12 Vaultwarden
- Pre-create backup.env: `touch ~/magi/vaultwarden/backup.env`
  (Required — without this file, docker compose config fails and breaks variable resolution for all services)
- Add `vaultwarden/docker-compose.yml` to `COMPOSE_FILE` in `.env`
- Add `VAULTWARDEN_HOSTNAME=vaultwarden.geo-front.net` to `.env`
- Create `~/magi/vaultwarden/.env` with:
  ```
  SIGNUPS_ALLOWED=false
  ADMIN_TOKEN=$(openssl rand -base64 48)
  ```
- Create account at `https://vaultwarden.geo-front.net` BEFORE adding `SIGNUPS_ALLOWED=false`
- Save ADMIN_TOKEN as secure note in Vaultwarden
- Access admin panel at `https://vaultwarden.geo-front.net/admin`
- Install Bitwarden browser extension, set server URL to `https://vaultwarden.geo-front.net`
- IMPORTANT: Use `docker compose down`/`up` (not restart) for env file changes to take effect

**Vaultwarden backup setup:**
- Create rclone config directory: `mkdir -p ~/magi/vaultwarden/backup/rclone`
- Fix ownership: `sudo chown -R 1000:1000 ~/magi/vaultwarden/backup`
- Configure rclone on local machine, copy rclone.conf to `~/magi/vaultwarden/backup/rclone/rclone.conf` on server
- Remote name must be `RcloneBackup`
- Populate `~/magi/vaultwarden/backup.env` with `RCLONE_REMOTE_NAME`, `RCLONE_REMOTE_DIR`, `CRON`, `ZIP_PASSWORD`, `BACKUP_KEEP_DAYS`, `TIMEZONE`
- Start container: `docker compose up -d vaultwarden-backup`
- Test: `docker exec vaultwarden-backup /app/backup.sh`

**Vaultwarden CLI (`bw`) on nerv:**
- Install the standalone `bw` binary to `/usr/local/bin/bw` (no Node dependency — use the standalone release, not the npm package).
- Point it at the self-hosted server: `bw config server https://vaultwarden.geo-front.net`
- Log in as the **dedicated service account** (separate from the personal vault, holds only machine-generated service credentials). Do not use the personal vault for automation.
- Unattended unlock reads the master password from a file outside the repo:
  `SESSION=$(bw unlock --passwordfile ~/.config/bw-service-pass --raw)`
  The password file is `chmod 600`, owned by gendo, and never tracked.
- `BW_SESSION` does not persist across shells, so every invocation must unlock fresh, act (with `--session "$SESSION"`), then `bw lock`.
- The Vaultwarden container's healthcheck comes from the upstream image, not the compose file — do not add a compose healthcheck override for it.

### 3.13 Autobrr
- Add `AUTOBRR_HOSTNAME=autobrr.geo-front.net` to `.env`
- `mkdir -p /mnt/data/torrents/ratio-building && chown 1000:1000 /mnt/data/torrents/ratio-building`
- `docker compose up -d autobrr`
- Navigate to `https://autobrr.geo-front.net` and create admin account
- Settings → API Keys: copy key, add to `.env` as `AUTOBRR_API_KEY`
- `docker compose restart homepage`
- Settings → Clients: add qBittorrent (host=`vpn`, port=`8080`, username=`admin`, password=qbit password)
- Settings → Clients: add Sonarr (host=`sonarr`, port=`8989`, no SSL, API key from `.env`)
- Settings → Clients: add Radarr (host=`radarr`, port=`7878`, no SSL, API key from `.env`)
- Settings → Clients: add Sonarr-anime (host=`sonarr-anime`, port=`8990`, no SSL, API key from `.env`)
- Settings → Clients: add Radarr-anime (host=`radarr-anime`, port=`7979`, no SSL, API key from `.env`)
- Settings → IRC: configure IRC networks as needed for your indexers
- Settings → Indexers: add indexers as needed
- Filters → Create filters to route grabs to the appropriate arr instance or qBittorrent category

### 3.14 Dozzle
Container log viewer. Profile-gated (`dozzle`) with simple file-based auth.
- Add `DOZZLE_HOSTNAME=dozzle.${BASE_HOSTNAME}` to `.env` (non-secret, derived)
- Enable the profile: add `dozzle` to `COMPOSE_PROFILES` in `.env`
- First start creates the bind-mount data dir owned by **root**, so hand it to
  `gendo` before writing the auth file (needs a real TTY for sudo):
  `ssh -t gendo@nerv "sudo chown gendo:gendo ~/magi/dozzle"`
- Generate the admin user (bcrypt-hashed; stays server-only, `/dozzle/` is gitignored):
  `docker run --rm amir20/dozzle generate gendo --password '<password>' --name "Gendo Ikari" > ~/magi/dozzle/users.yml`
- `docker compose up -d --force-recreate dozzle`
- Verify: `https://dozzle.geo-front.net` redirects to `/login`; log in with the credentials above
- Save the credentials in Vaultwarden

## Phase 4: Verification

### 4.1 VPN Leak Check
```bash
docker exec vpn wget -q6 -O- ifconfig.me  # should fail or return AirVPN IP
docker exec qbittorrent curl -s ifconfig.me  # should return AirVPN IP
```

### 4.2 Test Download
- Add a test torrent via Sonarr or Radarr
- Verify it appears in qBittorrent
- Verify it imports to media folder after completion
- Verify Jellyfin picks it up

### 4.3 QuickSync Verification
- Play content in Jellyfin that requires transcoding
- Dashboard > Activity: confirm hardware transcoder is active

