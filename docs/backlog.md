# MAGI Project Backlog

## Pending Tasks

### Infrastructure
- **Storage-rebuild restore in progress (2026-12-05)**; the authoritative state is `~/storage-rebuild-checkpoint.md` on nerv. Done: pool on disk1, USB media copy, Jellyfin 12.4 migration, pinned images, tracker breach key rotation, and Vaultwarden service-secret sharing. Next: Jellyfin scan, arr bring-up with grabs blocked (see CLAUDE.md "Grab safety"), Library Import of extras UNMONITORED, Bazarr, Seerr, homepage, then qBittorrent.
- **qBittorrent restart plan:** all 181 old torrents have no data on the pool (0 matches), and many announce with a revoked passkey. Remove the torrent entries before qBittorrent announces, then rebuild ratio via cross-seed (data-based) against the restored library. Update autobrr's tracker keys from Vaultwarden before re-enabling its filters.
- **Pin remaining floating images**: prowlarr, byparr, profilarr, traefik-certs-dumper, autoheal, watchtower, vaultwarden, rclone-backup, adguardhome and dozzle were pinned 2026-12-06 to the versions already running. ✓ Since then: unpackerr pinned v1.0.0 (PR #63), traefik 3.6.25 (PR #66), gluetun v3.41.3 (PR #74); Renovate now opens reviewable PRs for pin bumps (PR #73, see `docs/playbooks/UPGRADE_IMAGES.md`). Still floating: the images of services that are off (profile-gated services and the optional compose files). Watchtower no longer updates any of the pinned images, including itself. Autoheal and rclone-backup are pinned by digest (no versioned tag matched): to bump one, read the release notes, then replace the `@sha256:` value with the digest that `docker buildx imagetools inspect <image>:latest` prints.
- **Healthchecks:** partly fixed (PR #64 healthchecks, PR #74 vpn now uses Gluetun's real tunnel healthcheck; CI lint from PR #73 checks pins and healthchecks). Re-check any remaining curl healthchecks with no timeout or start_period (against the CLAUDE.md rule). A long start_period on Jellyfin would remove the need to pause autoheal during migrations.
- **Reboot test + BIOS update (at the machine):** do a supervised reboot to prove boot order after the 2026-12 changes (pool mount, Docker after the pool, Traefik on the AT-Field IP via `ip_nonlocal_bind`, both exit nodes, claude-rc), then the BIOS update below in the same visit.
- **BIOS update** (priority, security): nerv runs HP BIOS Q01 Ver. 02.04.01 from 2018-09-13. Get the current Q01 BIOS for the EliteDesk 800 G4 SFF from HP's support site and read its release notes (security fixes such as Intel CPU microcode and firmware advisories). fwupd is not installed. The likely route is HP's BIOS-integrated update from USB or network (F10 setup). Do it while physically at the machine, with a UPS or at least no outage risk, and with services stopped. Afterwards, re-check boot order, that SATA mode is AHCI, and that the NVMe still boots.
- **Host hardening review** (findings from a read-only check on 2026-12-05; fixes still to plan, each through the reviewer pass plus go):
  - **SSH**: sshd listens on all interfaces (`0.0.0.0:22`/`[::]:22`) with default settings (password auth allowed), BUT ufw (default deny incoming) only allows 22 on `tailscale0` — verified 2026-12-05 with `sudo ufw status verbose` (also 41641/udp Tailscale, 445/139 Samba on tailscale0 only). So SSH is NOT reachable from LAN/internet. **Still open (2026-12-07):** turn SSH password auth off: key-only auth (`PasswordAuthentication no`) and `PermitRootLogin no`, done carefully so you can't lock yourself out (test a second session with the key first).
  - **Secure Boot is disabled.** Evaluate enabling it. Debian ships a signed shim and kernel, so it normally works; check after the BIOS update.
  - **BIOS settings:** set a BIOS admin password; disable unused boot devices and USB boot after the BIOS update; consider HP Sure Start settings.
  - **fail2ban** is not installed. It is less critical if SSH is Tailscale-only, but useful for any service exposed beyond it.
  - **Docker:** check that no container publishes ports on 0.0.0.0 that bypass ufw. Docker's iptables rules skip ufw; see also the Traefik 0.0.0.0 note below. Review services that mount the docker socket (homepage, dozzle, watchtower, autoheal, traefik).
  - **Watchtower auto-updating `:latest`** is a supply-chain and breakage risk (cf. Profilarr v1→v2). Consider pinning critical images or using notify-only mode for them.
  - **Samba Debian defaults**: the ansible smb.conf template (PR #79) mirrors live nerv, which still carries Debian's packaged defaults: `usershare allow guests = yes`, `unix password sync = yes`, and the `[homes]`, `[printers]` and `[print$]` shares. Only `[geofront]` is used. Tighten them (`usershare allow guests = no`, drop the unused shares) in the template, then apply with `--tags samba --check --diff` first. The ports are AT-Field-only through ufw, so this is low priority.
  - **unattended-upgrades** is active (security updates apply automatically; Automatic-Reboot is false). Check periodically that a reboot is not pending after kernel updates.
- **Replacement boot NVMe (~1TB)**: replaces the 128GB M.2, which holds the OS and every service config. This is where irreplaceable data (Immich photos, documents) should live, not the media pool. Plan an offsite backup for it too, since a single NVMe has no redundancy. Shopping requirements: M.2 2280 NVMe (the current drive is M.2 2280; confirm the slot's PCIe generation and lanes in HP's 800 G4 SFF spec). Prefer DRAM cache, or at least HMB, over DRAM-less, because Immich and app databases do lots of small random writes. Look at TBW endurance, and a TLC drive over QLC if the price is close. ~1TB is enough for OS, configs, Immich and documents. Migration plan to be written before the swap (clone vs reinstall, then restore ~/magi).
- **Record RAM layout:** run `sudo dmidecode -t memory` (slots used, max supported) and add it to CLAUDE.md Hardware. That's relevant if Immich or Ollama need more than 16 GB.
- AUTOBRR_HOSTNAME: already added to .env.example ✓
- VAULTWARDEN_HOSTNAME: already added to .env.example ✓
- Rename docker network from `docker-compose-nas` to `nerv` in docker-compose.yml
  and adguardhome/docker-compose.yml — done ✔
- Add recyclarr to docker-compose.yml (image: ghcr.io/recyclarr/recyclarr:8, 
  user 1000:1000, RECYCLARR_CREATE_CONFIG=true)
- Daily VPN restart cron ✓. Since 2026-12-07 (PR #78): 04:00 restarts vpn, waits for healthy, then qbittorrent; 04:05 restarts vpn-exit, waits for healthy, then nerv-vpn-ts. Fixed 2026-12-06: it restarts vpn, waits for healthy, then restarts qbittorrent (the old plain `docker restart vpn` left qBittorrent without network for ~10 min daily until autoheal). Possible later test (T-0105): Gluetun's own health check (`HEALTH_RESTART_VPN=on`) may make the cron unnecessary; disable it for a week and watch Gluetun logs for internal "restarting VPN" events.
- ~~Set up snapraid alongside mergerfs for parity protection~~: decided against (2026-12-05). The pool holds only re-downloadable media, so it is mergerfs-only with no parity. A failed drive means re-downloading its files.
- **Replacement disk2** (warranty, pending): when it arrives, follow `docs/setup-runbook.md` §1.5 and `~/storage-rebuild-checkpoint.md`. In order: power off and install (confirm POST passes, no error 301); identify by serial; SMART baseline file plus long test (~24h); wipefs/parted/mkfs by by-id with label `disk2`; restore its fstab line with the NEW UUID and the two-branch mergerfs line (kept commented in /etc/fstab); verify (by file path), daemon-reload, mount, restart the pool via systemctl; re-run proof tests T1–T5. No data rebuild is needed: disk2 held no data when it failed. Restarting the pool needs either a sudoers rule for `systemctl restart mnt-data.mount` or a reboot while the user is at the machine.
- **Back up `~/magi` (service configs and databases)**: the arr libraries, Jellyfin history and Vaultwarden data are all on the single NVMe. ✓ Interim local restic backup to disk1 installed 2026-12-07 (see CLAUDE.md "Backups"). Still pending: an offsite copy (D-2). **Plan drafted (2026-12-07):** restic copy to Backblaze B2 (owner-private D-2 drafts); waiting on the owner's B2 account and key. Today the only offsite backup is vaultwarden-backup (Vaultwarden data only).
- **vaultwarden-backup: switch rclone to your own Google client_id** (deferred 2026-12-05). **Plan drafted (2026-12-07):** waiting on the owner's Google Cloud OAuth client; the shared client_id NOTICE was still present on the 2026-12-07 verification run.
  - **Status:** backups WORK. Daily 02:00 uploads to Drive were verified (backup.20261204/05.zip present; gaps only on days nerv was off). The "couldn't find root directory ID" errors are only the container's startup check failing right after a boot, before the network is up; it restarts and recovers.
  - **Risk:** the remote uses rclone's SHARED Google Drive client_id, which rclone says "will stop working during 2026" (no date given). When it does, uploads stop silently.
  - **Fix (~20 min, user does the browser/secret parts):** per https://rclone.org/drive/#making-your-own-client-id:
    1. In Google Cloud Console: new project → enable the Google Drive API → consent screen (External, scope `.../auth/drive`, add yourself as a test user) → OAuth client of type "Desktop app" → **Publish app** (in Testing mode the grant expires after a week). Store the client_id and secret in Vaultwarden.
    2. On a PC with a browser: `rclone authorize "drive" "<client_id>" "<client_secret>"` (syntax confirmed on rclone v1.76.0), then accept the "unverified app" screen and copy the token.
    3. On nerv: back up `~/magi/vaultwarden/backup/rclone/rclone.conf`, then `docker exec -it vaultwarden-backup rclone config` → edit `RcloneBackup` → set client_id and client_secret → no auto-browser → paste the token.
    4. Verify: `rclone lsf` works and the "shared client_id" NOTICE is gone.
  - ✓ `rclone.conf` permissions tightened (2026-12-06), and all secret config files are mode 600 (2026-12-07). Still to do: add a freshness check (warn if the newest backup in Drive is older than ~2 days), since failures are silent.
- **Router DHCP reservation for nerv**: nerv's LAN address comes from DHCP and changed once already (the old AdGuard rewrite pointed at a dead address). Reserve it on the router (still open; owner task; plan in the owner-private hardening drafts). Since the AT-Field cutover and the geo-front.net split DNS, nothing in daily use depends on the LAN address. Optional: use AdGuard as the LAN DNS for devices not on the AT-Field.
- ✓ **Rotate the zip password and the `bw` service password** (2026-12-07): both now 40-char random; vaultwarden-backup switched to `ZIP_TYPE=7z` (AES-256, names hidden), verified from Drive. Old zip password kept until 2027-01-07 for the remaining `.zip` archives; then remove it everywhere. Follow-up: docs PR (`vaultwarden/README.md` and CLAUDE.md still say zip).
- ✓ **Install the Renovate GitHub app** (2026-12-07): PR #73 merged (Renovate config, CI lint, UPGRADE_IMAGES playbook); owner installed the Mend Renovate app (Scan and Alert, magi only).
- **Phone alerts (ntfy + Healthchecks.io)**: PR #81 merged (2026-12-07): ntfy, `alerting/nerv_alert.py`, Healthchecks.io wiring, smartd hook. **Not deployed yet:** owner steps in `alerting/README.md` (Healthchecks.io account and checks, ntfy secrets, iPhone app). Replace the live restic cron line with the wrapped one before any Ansible run. One manual test: smartctl standby detection on a spun-down disk1.
- ✓ **Ansible first-run safety** (2026-12-07): PR #79 merged; owner ran `--check --diff` on nerv: 0 failed, changes cosmetic only. Real apply deliberately not run; keep for a rebuild or the NVMe swap and re-run `--check` first. `traefik_nerv_ip` lives in gitignored `ansible/host_vars/nerv.yml`.
- ✓ **Bazarr web UI auth decision** (2026-12-07): stays OFF, behind `at-field-admin` like the arrs.
- **Missing-media decisions**: the owner is reviewing the missing-media decision sheet (Seerr completed-but-deleted requests overlapping the restore, plus a few requests that match no arr entry). Apply the decisions after review, with grab safety in force.
- **UPS for nerv**: a power outage on 2026-12-02 caused an unclean shutdown. disk1 came back clean, but the pool will hold real data soon.
- **Storage rebuild follow-ups** (see `~/storage-rebuild-checkpoint.md`):
  - Bring homepage back. It mounts /mnt/data, so the pool must be up.
  - Data restore:
    - Set Jellyfin libraries' real-time monitoring back to on, and delete `~/magi/jellyfin/ScheduledTasks/7738148f-fcd0-7979-c7ce-b148e06b3aed.js` to restore the default scan trigger.
    - Deal with Seerr's Media Availability Sync (still enabled, daily 05:00) before recreating seerr.
    - Recreate the removed storage containers: sonarr, sonarr-anime, radarr, radarr-anime, bazarr, qbittorrent, unpackerr, jellyfin, homepage and seerr; cross-seed only if its profile is re-enabled.
- **Open question: USER_ID.** CLAUDE.md says USER_ID/GROUP_ID should match shinji, and the TRaSH chown example uses shinji. But `.env` has USER_ID=1000 (gendo), the pool roots are owned 1000:1000, and Known Issues → Permissions says containers run as gendo. Decide which is correct and fix the other.
- Flaresolverr/Byparr healthcheck: the running container's healthcheck calls curl with a 15m interval (contradicts the wget convention and the "Byparr: removed broken compose healthcheck" note). Check what image and healthcheck are actually deployed.
- Consider upgrading RAM from 16GB if running LLM (Ollama) in future
- Autobrr IRC announce: configure IRC announce for private trackers A and B in autobrr Settings → IRC. Then create filters routing TV/anime/movies to correct arr instances.
- qBittorrent seeding rules: verify minimum seed time and ratio are set correctly for each private tracker category to avoid HnR violations (seed per each tracker's rules).
- ~~LVM restructure~~: superseded (2026-11). The drives were rebuilt as a mergerfs pool with `category.create=pfrd`, which makes hardlinks work across both disks (proof tests T1–T5 passed). LVM is not needed.
- Replace copies with hardlinks: run `hardlink -v /mnt/data/torrents /mnt/data/media` to convert existing duplicate files to hardlinks. Already run on May 20 2026 for existing library. Re-run after any bulk imports.
- ✓ (2026-12-07, PR #66 cutover) Traefik no longer binds 0.0.0.0 on 80/443: it binds only on the AT-Field IP, with no LAN web access, and `ip_nonlocal_bind` covers the boot-order risk (see CLAUDE.md Networking). If any service ever appears reachable off the AT-Field, re-check Docker iptables rules and IPv6 first.
- apt upgrade on nerv — 103 packages pending, Debian bumped 13.4 to 13.5. Do during a maintenance window when cross-seed is idle and no seeding is at risk; check for a required reboot afterward and confirm the VPN container and qBittorrent come back healthy.

#### Done (2026-12-07)
- **AT-Field-only web access (PR #66 cutover)**: Traefik on the AT-Field IP only, two-tier allowlist, owner device tests passed. ✓ 2026-12-07
- **Exit nodes**: `nerv` (home IP) and `nerv-vpn` (AirVPN, PR #71) deployed and tested; tailnet DNS works through both. ✓ 2026-12-07
- **Vaultwarden backup includes `rsa_key.pem`** (PR #70): the zip holds the db plus all of `vw-data`; verified from Drive. ✓ 2026-12-07
- **Jellyfin stalled 24h tasks**: run once and given daily 04:30–05:00 triggers. ✓ 2026-12-07
- **Secret file modes**: secret config files set to 600. ✓ 2026-12-07
- **Recovery secrets custody**: zip, `bw` service, Vaultwarden master and restic passwords copied off-server (owner-held copies). ✓ 2026-12-07
- **Repo genericization (PR #69)**: generic private-tracker wording; PT rules moved to the Vaultwarden PT item. History not rewritten (owner decision). ✓ 2026-12-07
- **Tailnet DNS via AdGuard**: global nameserver AdGuard on nerv's AT-Field IP, Override DNS on, Use with exit node on; nerv itself `--accept-dns=false`; containers restarted after the host DNS change (not vpn/qbittorrent/nerv-vpn-ts). ✓ 2026-12-07
- **Split DNS `geo-front.net` -> 1.1.1.1** (Tailscale console, Use with exit node on): the Cloudflare-hosted CASPER keeps resolving when nerv or AdGuard is down (tested with AdGuard stopped). AdGuard also has exact `casper` exception rewrites ahead of the wildcard. Documented in CLAUDE.md and `AT_FIELD_WEB_ACCESS.md` W7. ✓ 2026-12-07
- **Local restic backup**: `~/bin/magi-local-backup.sh`, cron 03:17, repo on disk1; first run and restore test passed. ✓ 2026-12-07
- **Renovate + CI lint (PR #73)**: Renovate config, compose validation for every file and profile, pin/healthcheck lint, `UPGRADE_IMAGES.md` playbook; Renovate app installed. ✓ 2026-12-07
- **Log rotation + Gluetun pin (PR #74)**: json-file 10m x3 on all services, Gluetun pinned v3.41.3, vpn healthcheck tests the real tunnel; all containers recreated. ✓ 2026-12-07
- **Ansible drift fix (PR #76)**: playbook matches live nerv. Merged only; first run still open (see Infrastructure). ✓ 2026-12-07
- **AirVPN NYC pin (PR #77)**: `AIRVPN_CITY` sets Gluetun's server city (was any-US, ~70 ms; now ~5 ms). ✓ 2026-12-07
- **Separate vpn-exit tunnel for nerv-vpn (PR #78)**: new Gluetun service `vpn-exit` (profile `exit-node`, its own AirVPN device, no forwarded port) hosts nerv-vpn-ts, so qBittorrent downloads no longer saturate exit-node traffic; leak test passed; cron split 04:00/04:05. ✓ 2026-12-07
- **AdGuard Home admin password rotated**: new random password in Vaultwarden `services` ("AdGuard Home admin"); agents can use the AdGuard API through it. ✓ 2026-12-07

### Services To Add
- ✓ **PT ratio-building cleanup** (T-0103) live 2026-12-06 via pt-fl category share limits (see CLAUDE.md); ratio limit raised 1.0 → 1.05 on 2026-12-07 for tracker-ratio margin. Remaining: remove `pt-fl` torrents only once the PT's minimum seed time OR ratio is met, whichever first (the category share limits handle this). Never earlier (hit-and-run). After a day of data, size the daily cap (T-0104) from real upload throughput, not storage. **Open: review the 8/day cap after 72 h of `~/backups/pt-metrics.csv` data, due 2026-12-09.**
- **Cross-seed daemon mode** (still open 2026-12-07; cross-seed is OFF, its config.js has qBittorrent credentials since 2026-12-06): the recovery run used a one-shot `dataDirs` search config. Strip `dataDirs` and switch cross-seed to daemon mode for ongoing cross-seeding of new downloads. When doing so, watch for injected torrents landing stopped/"done" and not announcing.
- Immich: photo management, add when ready (note: needs ~3-4GB RAM, heaviest service)
- Ollama + Open WebUI: local LLM, CPU only at 16GB RAM, expect ~5-10 tok/sec
- Flaresolverr: replaced with Byparr (ghcr.io/thephaseless/byparr:latest), running on port 8191 ✓
- Cleanuparr: add to compose for automated queue cleanup (removes stalled/malicious
  downloads, triggers re-search). Image: ghcr.io/cleanuparr/cleanuparr:latest. Has web UI on port 11011.
- Maintainerr: add to compose for long-term library management (removes unwatched
  content to free disk space). Add when library has significant content.
- Anime autobrr filters: add Anime TV → Sonarr-anime and Anime Movies → Radarr-anime
  filters in autobrr when ready
- Jellyfin anime plugins: Install AniDB and AniList plugins from Jellyfin plugin catalog
  for accurate anime metadata. Configure in anime library settings after installing.
- **Deal watcher + social capture (feeds the owner's "discovery digest" vision; planned 2026-12-10):**
  - Goal: fast alerts for short-lived freebies and promo codes (e.g. a free coffee code that is gone within an hour). Each alert says which brand app, if any, is needed to redeem.
  - Sources: a few aggregators (Slickdeals, Hip2Save) plus deal and freebie accounts on X, Instagram and TikTok. Following individual brands is out of scope. The owner sends account handles as he finds them.
  - Discovery (one-off, owner's computer): a Claude in Chrome or computer-use session, logged into burner accounts, finds the best food-deal and freebie accounts. The owner reviews the list. This runs on the owner's computer because nerv has no browser.
  - Watching (always on, nerv): small scripts poll the chosen accounts every 1–2 minutes (twscrape for X, instaloader for Instagram, yt-dlp for TikTok, RSS for the aggregators). A cheap keyword filter runs first and AI only reads posts that pass it, so idle checks cost no AI usage. Alerts go to Telegram (Bit) or ntfy.
  - Owner steps: create burner X, Instagram and TikTok accounts with a separate email and, where possible, no real phone number. Store their logins in Vaultwarden `services`, never in chat or the repo.
  - Same scripts later capture the owner's saved and bookmarked posts into the discovery digest.

#### Done
- **Autobrr**: deployed, IRC connected, filters configured (Freeleech, TV→Sonarr, Movies→Radarr) ✓
- **Vaultwarden**: deployed, signups disabled, admin panel enabled, Bitwarden extension connected ✓
- **Profilarr**: deployed, Dumpstarr database linked, all four arr instances connected ✔. Correction (2026-12-06): all four connections are on manual sync and none has ever synced (no last sync time). The only scheduled jobs are Repository Sync and Backup.
- **Dozzle**: deployed (amir20/dozzle:latest, v10.6.5) via the ADD_SERVICE playbook. Container log viewer at dozzle.geo-front.net, gated behind the `dozzle` compose profile (now in server COMPOSE_PROFILES so it starts with the stack). Read-only docker socket, native `/dozzle healthcheck` (no shell/wget in image), simple file-based auth enabled (DOZZLE_AUTH_PROVIDER=simple, user `gendo`, hashed users.yml at ~/magi/dozzle/users.yml — server-only, `/dozzle/` gitignored). Login verified (correct creds → 200+JWT, bad creds → 401). ✓
- **Vaultwarden CLI on nerv**: installed the Bitwarden CLI (`bw`, standalone binary at `/usr/local/bin/bw`, no Node dependency) pointed at the self-hosted Vaultwarden. Logged in as a dedicated **service account** separate from the personal vault, holding only machine-generated service credentials. Unattended unlock configured via a password file at `~/.config/bw-service-pass` (chmod 600, owned by gendo, outside the repo, never tracked). Verified full read/write: unlock, create item, read back, delete, lock. Rides the existing Vaultwarden GDrive backup since it is the same database. ✓
- **Cross-seed steady-state**: switched from the one-shot recovery config (`dataDirs`) to ongoing daemon mode with `useClientTorrents`. Scoped to private trackers only (public indexers deliberately excluded from the torznab array). Prowlarr API key now passed via `PROWLARR_API_KEY` env var in compose rather than hardcoded in config.js. `searchCadence` and `rssCadence` set — without them the search job is disabled and the daemon does nothing. Closes the parked cross-seed daemon backlog item. ✓
- **Vaultwarden SIGNUPS_ALLOWED drift**: was found set to `true` (runbook says it should be `false` after account creation). Fixed. ✓

### Configuration
- Vaultwarden backup: configured rclone-backup with Google Drive (RcloneBackup remote), daily 2am cron, 30 day retention, zip encrypted. Backup verified working. ✔
- Private trackers A and B: added to Prowlarr with general tag, seed ratio and seed time per each tracker's rules. IRC announce setup pending in autobrr.
- Autobrr filters for private trackers A and B: pending — need IRC announce configured and filters created for TV, anime, movies routing
- Profilarr v2 migration: pending (still open 2026-12-07) — v2 released May 2026, not compatible with v1. Wait for stability before migrating. A careless sync would overwrite the size ceilings, re-enable upgrades, change naming and zero banned-group CFs: plan the sync scope first. New image will be ghcr.io/dictionarry-hub/profilarr:latest
- Gluetun control server auth: pending — Gluetun will require auth on /v1/vpn/status in v3.40. Configure before upgrading.
- Quality Definitions: 1080p max sizes set 2026-12-06 from real release samples, not TRaSH (MiB/min; preferred = max). Radarr: WEBDL/WEBRip-1080p 180, Bluray-1080p 260. Sonarr: WEBDL/WEBRip-1080p 130. Radarr Anime: WEBDL/WEBRip-1080p 150, Bluray-1080p 260. Sonarr Anime unchanged (WEB 130, Bluray 155, HDTV 125); anime TV was not tuned, by owner decision. Min sizes unchanged. Upgrades stay off on all four profiles. ✔
- Radarr auto-upgrades: verify "Upgrades Allowed" is disabled / the upgrade cutoff is set in the Movies 1080p profile (fix applied — confirm it stuck) so upgrade churn does not burn PT download credit and ratio.
- Rotate the Prowlarr API key — it was pasted into a chat session during cross-seed configuration.
- Unpackerr: add Sonarr Anime and Radarr Anime instances to docker-compose.yml environment variables.
- First real run of CONFIGURE_SERVICE: use it on the next genuinely config-driven service (e.g. a Recyclarr/Profilarr sync config) as its validation-and-hardening pass.
- Bazarr: fixed — was using opensubtitles.org credentials instead of opensubtitles.com. Account created on .com, authentication now working.
- Sonarr Anime: when adding series, always set Series Type to Anime (not Standard). Also set default Series Type to Anime in Seerr → Settings → Sonarr Anime instance.
- Jellyfin: verify QuickSync QSV is actually being used during transcoding 
  (play content and check Dashboard > Activity)
- Jellyfin anime plugins: AniDB, AniList, and TheTVDB plugins installed and configured. Anime library metadata downloaders set to AniDB > AniList > TheTVDB > TheMovieDb. Image fetchers same order. AniDB enabled for Seasons and Episodes.
- Seerr anime metadata provider: changed from TMDB to TheTVDB for anime. Series stays as TMDB.
- Cross-seed: config directory created at ~/magi/cross-seed/. Setup not yet complete — needs config.js with Prowlarr Torznab URLs and qBittorrent connection (credentials: T-0106). Service already in docker-compose.yml behind cross-seed profile. Key config notes: qBittorrent connects via vpn:8080 not qbittorrent:8080, Prowlarr URLs use prowlarr:9696 internally.
- Cross-seed Prowlarr API key: passed to the container via `PROWLARR_API_KEY` in docker-compose.yml, and the server-side gitignored config.js references it as `process.env.PROWLARR_API_KEY` to build the Torznab URLs. Both halves are required — the compose env var is inert without the config.js reference, and config.js will get an undefined key without the compose env var.
- Bazarr: configured with OpenSubtitles provider, English language profile ✓
- Seerr: setup wizard complete, connected to Jellyfin, Sonarr, Sonarr-anime, Radarr, Radarr-anime ✓
- Subdomain routing: all active services migrated from path-prefix to subdomain routing ✓
- Wildcard TLS cert: configured in Traefik, covers *.geo-front.net ✓
- AdGuard DNS rewrite: wildcard *.geo-front.net → nerv's AT-Field IP (since the AT-Field cutover); tailnet DNS uses AdGuard as its global nameserver (see CLAUDE.md "DNS on the AT-Field") ✓ 2026-12-07
- Prowlarr: indexers added, connected to all four arr instances ✓
- Sonarr/Radarr/Sonarr-anime/Radarr-anime: root folders configured, quality profiles synced
  via Recyclarr, connected to Prowlarr and qBittorrent ✓
- Recyclarr: being replaced by Profilarr — do not use. Media naming was configured and is still active in arr instances.
- Flaresolverr: replaced with Byparr (ghcr.io/thephaseless/byparr:latest), running on port 8191 ✓
- Watchtower: configured with WATCHTOWER_SCHEDULE=0 0 3 * * * (3am daily), TZ, and WATCHTOWER_CLEANUP. Debug mode removed. Automated image updates active.
- Byparr: removed broken compose healthcheck (curl not in image). Byparr has a built-in healthcheck at /health — no override needed.
- Watchtower scheduling and unattended-upgrades for apt: add to backlog as future automation items.
- Test download: verified end to end with The Lighthouse ✓
- Homepage: NGE theming - NERV terminal aesthetic, orange/black color scheme,
  themed service names (MAGI System title, Unit-01 for Jellyfin, etc)
- qBittorrent: password changed ✓

### DevOps
- Set up branch protection rules on master in GitHub
  (require PR, require compose validation to pass before merge)
- Create docs/dev-setup.md with full WSL dev machine setup steps
- Encode all manual server setup steps into Ansible playbook:
  - Samba install and share config
  - mergerfs + fstab setup
  - Tailscale install
  - Docker install
  - Directory structure creation (/mnt/data/media/movies, tv, anime, music, 
    /mnt/data/torrents)
  - seerr config directory pre-creation with correct ownership
- Test and validate full Ansible playbook end-to-end on a fresh Debian install
- Fix the review-bot poll loop detection in all three playbooks — "Claude finished" appears in the placeholder comment, so the loop can break early. Detect a real review by run duration or by the presence of actual review content.
- Evaluate Dependabot for GitHub Action version updates. Actions were briefly SHA-pinned during the review-bot debugging and then reverted to floating tags (the pin was based on a wrong diagnosis). Floating tags are fine, but Dependabot would surface new versions as reviewable PRs rather than swapping them in silently.

#### Done
- **CONFIGURE_SERVICE playbook**: created `docs/playbooks/CONFIGURE_SERVICE.md`, the companion to ADD_SERVICE for config-driven services whose value lives in a hand-authored config file containing secrets, external API calls, or destructive actions. Covers config classification (secret / environment-specific / safety-behavior), a mount-visibility-and-breadth precondition, a handoff checkpoint where the human fills secrets server-side, a one-time-vs-steady-state distinction, and a gated human-watched first run that verifies the intended END STATE, not just that execution completed. cross-seed is the worked example. ✓
- **Playbooks README / orchestrator**: created `docs/playbooks/README.md` as the index and router for the playbook set — routing guide (ADD vs REMOVE vs CONFIGURE), shared conventions stated once (SSH precondition, clean-tree, valid-config, the @claude two-round review cap, the root-owned-bind-mount chown chain, secrets-never-in-tracked-files), a capability map, and a roadmap of future playbooks. ✓
- **gitleaks secret scanning (CI)**: added `.github/workflows/gitleaks.yml` running gitleaks on every PR and on push to master, with custom rules in `.gitleaks.toml` for this repo's exposure surface (PT passkeys/announce URLs, *arr and Prowlarr API keys, RFC1918 addresses). Full git history audited (281 commits) — clean, no leaks. `GITLEAKS_VERSION` pinned and actions SHA-pinned since this is the supply-chain/secret-hygiene workflow itself. ✓
- **Playbook credential-persistence checkpoint**: ADD_SERVICE.md and CONFIGURE_SERVICE.md now encode the real `bw` procedure (prereq check, unlock fresh since `BW_SESSION` does not persist across shells, create `magi/<service>` entry, verify the write by reading it back, lock). Wired to the correct lifecycle points — pre-run credentials at the Handoff Checkpoint, first-run-minted credentials before daemon promotion in Gated First Run, and first-boot log credentials in ADD_SERVICE step 6. README documents that the procedure is intentionally duplicated across playbooks (indirection in a spec an executor follows step-by-step is worse than duplication) and that edits must be synced across all copies. ✓

## Maintenance

- **VPN container scheduled restart**: daily cron on nerv at 4am to prevent AirVPN WireGuard
  session stalling. It must restart qbittorrent after vpn is healthy (see runbook §3.9). Since PR #78: 04:05 does the same for vpn-exit -> nerv-vpn-ts.
  Add via `crontab -e` as gendo on nerv. Also consider encoding in Ansible.

## Known Issues & Solutions

### Hardlinks not working with mergerfs across drives (resolved 2026-11)
Symptom: `Cross-device link error` on `ln` between `/mnt/data/torrents` and `/mnt/data/media`.
- **Real root cause:** the old fstab line had no `category.create`, so Debian's default `epmfs` (path-preserving) applied. Path-preserving policies make link/rename fail when the target directory exists only on the other disk. The May 20 workaround (moving media to disk2) only hid this.
- **Fix:** `category.create=pfrd`. mergerfs then clones the target path onto the source file's disk and links there. Proven by T1–T5 in `docs/setup-runbook.md` §1.5.6.
- **Containers:** they must bind `/mnt/data` as ONE volume (`-v /mnt/data:/data`). Two separate binds of the same pool are two mounts, and hardlinks between them always fail.

### Hardlink setup
For hardlinks to work, both the download client and arr apps must share the same filesystem. The TRaSH guide recommends qBittorrent mount as `/data/torrents` and arr apps as `/data`. This works only if torrents and media are on the same underlying physical drive. The upstream compose (`${DOWNLOAD_ROOT}:/data/torrents`) is correct per TRaSH — the issue was drive layout not volume mounts.

### Vaultwarden backup.env
- vaultwarden/docker-compose.yml references vaultwarden/backup.env for the rclone-backup service. This file must exist or docker compose config fails entirely, breaking variable resolution for ALL services (symptoms: labels missing from containers, env vars not interpolating). Fix: `touch ~/magi/vaultwarden/backup.env`. Add this to fresh install steps.

### Sonarr Anime series type
- Sonarr Anime series type must be set to Anime — there is no global default. Always add anime through Seerr where the default is configured, not directly in Sonarr Anime. If adding directly, manually set Series Type to Anime before saving or interactive search will use standard S01E01 format and return no results from Nyaa.

### Jellyfin series metadata conflicts
- When a long-running series has been rebooted or continued under a different arc, AniDB and TVDB may handle the season and episode structure differently, causing wrong images and episode metadata. Fix: go to the series in Jellyfin, use Identify to manually match to the correct TheTVDB entry, then go to Edit and lock all metadata fields to prevent AniDB from overwriting on future refreshes. Long term fix: split conflicting arcs into separate series in Sonarr Anime pointing to separate folders.

### Nyaa indexer settings (Prowlarr)
- Anime TV Nyaa indexer: enable "Improve Sonarr compatibility" and "Remove first season keywords"
- Anime Movies Nyaa indexer: enable "Improve Radarr compatibility"

### Quality Profile Sync
- **Recyclarr v8 custom format scoring broken**: Recyclarr v8 removed include templates.
  The guide-backed profile approach using trash_id does not auto-sync release group tiers
  (HD Bluray Tier 01/02/03, WEB Tier 01/02/03). Custom format scores for these groups
  do not apply correctly resulting in +0 scores for many releases in interactive search.
  Solution: Replace Recyclarr with Profilarr + Dumpstarr database.

### Vaultwarden
- **Vaultwarden env file**: after creating `~/magi/vaultwarden/.env`, must use
  `docker compose down vaultwarden && docker compose up -d vaultwarden`
  (not just restart) for env vars to be picked up by the container

### Permissions
- **seerr runs as node:node (UID 1000)** not as the configured USER_ID. 
  Pre-create config dir before stack starts:
  `sudo mkdir -p ~/magi/seerr/logs && sudo chown -R 1000:1000 ~/magi/seerr`
  This is encoded in Ansible but must be done manually on fresh installs until
  Ansible is fully tested.
- **update-config.sh requires ownership match** between running user and config dirs.
  Containers run as USER_ID (currently gendo UID 1000). Run script as gendo or with
  sudo if ownership mismatch occurs.
- **gendo UID changed from 1001 to 1000** during setup to avoid constant permission
  conflicts. shinji is now UID 1002. Containers run as UID 1000 (gendo).

### Networking
- **qBittorrent Server domains**: must be set to `*` (wildcard), not the subdomain hostname.
  The arr apps connect internally via vpn:8080 and will fail if Server domains is restricted.
- **AirVPN WireGuard session stalling**: VPN may appear connected but traffic stops
  after extended uptime. Workaround: restart vpn container manually with
  `docker restart vpn`, then `docker restart qbittorrent` once vpn is healthy. Long term fix: daily cron restart at 4am (see Maintenance).
- **AdGuard port 68 conflicts with host dhcpcd** — removed ports 68/tcp and 68/udp
  from adguardhome/docker-compose.yml. AdGuard DHCP server disabled, DNS only.
- **Verizon FiOS router DNS locked down** — cannot set custom DNS at router level.
  Workaround: set DNS manually per device to server LAN IP (192.168.x.x).
  Long term fix: put own router behind Verizon box in IP passthrough mode.
- **mergerfs mount drops if user sessions terminated abruptly**: likely root cause found in 2026-12. A pool started with `sudo mount /mnt/data` from a login or tmux session runs its mergerfs daemon in that user's cgroup, because sudo's PAM has no pam_systemd, so it dies with the session. Start or restart it with `sudo systemctl start mnt-data.mount` instead; check with `cat /proc/$(pgrep -x mergerfs)/cgroup`, which should show `system.slice/mnt-data.mount`. Old recovery, if it's already dropped: `sudo umount /mnt/data` (or `sudo fusermount -uz /mnt/data`), then `sudo systemctl start mnt-data.mount`.
- **COMPOSE_FILE must explicitly include docker-compose.override.yml** — Docker does
  not auto-load the override file when COMPOSE_FILE is set in .env. Always include:
  `COMPOSE_FILE=docker-compose.yml:adguardhome/docker-compose.yml:docker-compose.override.yml`

### Healthchecks
- Always use wget not curl. Curl is frequently absent from minimal images. Always include timeout and start_period. If the image has a built-in healthcheck (e.g. byparr), remove the compose override entirely rather than duplicating it.

### Watchtower debug mode overrides schedule
- WATCHTOWER_DEBUG=true causes watchtower to poll continuously and ignore WATCHTOWER_SCHEDULE. Always remove debug mode in production.

### GitHub Claude bot polling
- The bot edits its comment in place as it works. Do not poll based on comment count. Poll based on comment body containing "Claude finished" which signals the review is complete.

### Claude review bot returns a stub and exits in ~2s
The bot returning a stub ("I'll analyze this and get back to you") and exiting in ~2s is an **expired `CLAUDE_CODE_OAUTH_TOKEN`**, not an action-version problem. The workflow authenticates to GitHub fine (separate token) so it posts a placeholder comment, then fails to reach Anthropic and exits with a clean green run. Diagnose by checking the run log for `"total_cost_usd": 0` and `"is_error": true` — zero cost means the model was never invoked. Fix: regenerate the token (`claude setup-token`) and update the repo secret (`gh secret set CLAUDE_CODE_OAUTH_TOKEN`). Tokens expire roughly quarterly with no warning; the token was rotated on 2026-07-10. NOTE: a floating action tag moving is a plausible-looking red herring here — the v1 tag does move frequently, but read the error before theorizing about the environment.

### Review-bot poll-loop false positive
The review bot posts "Claude finished" in its **placeholder** comment before it has actually reviewed. The standard poll loop in all three playbooks breaks on that string and can exit before a real review exists. Symptom: the loop returns instantly with a short comment. Verify with `gh run list --workflow=claude.yml --limit 2` — a real review takes minutes, a stub takes seconds. The detection logic needs fixing.

### Git / GitHub
- **Fork always defaults to upstream base on PR creation** — always use gh CLI:
  `gh pr create --base master --head your-branch --title "title"`
- **GitHub Actions comment-triggered workflows only run from master** — workflows
  on feature branches won't trigger on PR comments until merged to master.
### Server Setup
- **vaultwarden/backup.env must exist**: touch ~/magi/vaultwarden/backup.env before bringing stack up, or compose variable resolution breaks globally.
- **sudo not installed on fresh Debian** — must su to root first and install:
  `su - && apt install curl sudo git htop ufw -y && usermod -aG sudo gendo`
- **Node.js via apt is outdated** — always install via nvm:
  `curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash`
  then `nvm install --lts`
- **SSH into server drops when terminating own session** — use tmpuser or shinji
  when needing to change gendo's UID/session while logged in as gendo.
- **Tailscale blocks local IP SSH after ufw enabled** — this is intentional.
  Only connect via Tailscale IP (100.x.x.x) after setup.

### Vaultwarden-backup crash loop
The rclone-backup container will crash loop at startup if backup.env exists but rclone config is missing or empty. Crash loop at 9000+ restarts was causing Docker daemon instability affecting other containers. Fix: configure rclone properly with a valid remote before starting the container. The rclone config must be at ~/magi/vaultwarden/backup/rclone/rclone.conf and backup.env must have RCLONE_REMOTE_NAME, RCLONE_REMOTE_DIR, CRON, and TIMEZONE at minimum.

### OpenSubtitles auth error in Bazarr
opensubtitles.org and opensubtitles.com are completely separate services with separate accounts. Bazarr's provider is opensubtitles.com — must have a .com account specifically. Using .org credentials causes AuthenticationError and 12-hour throttle.

### Containers stopping unexpectedly
If multiple containers stop simultaneously check docker inspect on vaultwarden-backup for restart count. A crash-looping container at high restart counts taxes the Docker daemon. Stop it with docker stop and fix the root cause before restarting.

### Private tracker ratio protection
Auto-upgrades in Radarr/Sonarr can trigger new downloads that affect ratio on private trackers. Set Upgrade Until cutoff in quality profiles to limit automatic upgrade behavior.

### Cross-seed data-based recovery (reseed existing library after unsatisfieds)
When torrents are removed from the client but the data still exists on disk, cross-seed can rematch and reseed without re-downloading. Key setup: mount the FULL data root into the cross-seed container (not just the torrents dir) so it can see the media library; point `dataDirs` at the media paths; use `matchMode: "flexible"` for renamed library files; keep `skipRecheck: false` so injected torrents are verified before seeding; `linkDir` must be on the same mount as the data (cross-device hardlinks fail). Run as a one-shot search (`docker compose run --rm cross-seed search`), not daemon, for a recovery pass. NOTE: injected torrents can land in a stopped/"done" state and silently not announce to the tracker — force-resume them and confirm they appear as seeding on the tracker. Data-based matching only recovers content still on disk; content that was downloaded-then-deleted is unrecoverable and is a tracker-waiver conversation, not a technical fix.

### Cross-seed search job disabled
If `searchCadence` is unset or null in config.js, the periodic search feature is disabled entirely and the job API returns "search: unable to run, disabled in config". Same for `rssCadence` and RSS scanning. Both must be set for the daemon to do ongoing work. Do NOT run `docker compose run --rm cross-seed search` while the daemon is running — it corrupts the SQLite database. Trigger searches via the job API endpoint instead.

### Cross-seed does not download content
Cross-seed matches data you already hold against torrents on your other trackers and reseeds it. `rssCadence` watches for new uploads that match your EXISTING library — it does not grab new releases. It does not conflict with Autobrr's freeleech-only grabbing; they are separate mechanisms.

### "Indexer unavailable" in the arrs usually means a failed GRAB, not a down indexer
Search is a cheap call that succeeds while the actual torrent-file fetch through Prowlarr fails (e.g. tracker returning an error page instead of a `.torrent`, or a download restriction). Diagnose by checking the Prowlarr-side download error, not just the arr's indexer status.

### PT unsatisfied-torrents incident (resolved)
Root cause was a per-indexer seed-time value that counted download time toward the seed window, so torrents fell short of the tracker's minimum seed time; a downstream removal then deleted them. Fixed by removing the bad timer (everything now seeds indefinitely), recovering all on-disk content via cross-seed, and requesting a staff waiver for the genuinely-unrecoverable remainder (deleted data / bulk-removed torrents). Set PT per-indexer seed time correctly going forward.

## Dev Machine Setup (WSL Ubuntu 24.04)

### One-time setup
```bash
# GitHub CLI
curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null
sudo apt update && sudo apt install gh -y

# Authenticate GitHub CLI
gh auth login
# Choose: GitHub.com, HTTPS, authenticate via browser
# Copy URL shown and open in Windows browser manually (WSL can't open browser)

# Set default repo
gh repo set-default giovanndiv/magi

# Node.js via nvm
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
source ~/.bashrc
nvm install --lts

# Claude Code
npm install -g @anthropic-ai/claude-code

# Git identity (use real GitHub email, themed name is fine)
git config --global user.email "your@github.email"
git config --global user.name "gendo"

# SSH key for GitHub (do inside WSL, not Windows)
ssh-keygen -t ed25519 -C "your@email.com"
cat ~/.ssh/id_ed25519.pub
# Add to GitHub Settings -> SSH keys
ssh -T git@github.com  # verify

# Clone repo
cd ~
git clone git@github.com:giovanndiv/magi.git
cd magi
git remote add upstream https://github.com/AdrienPoupa/docker-compose-nas.git
gh repo set-default giovanndiv/magi
```

### Git workflow
```bash
# Always branch before making changes
git checkout -b feat/your-feature

# Commit and push
git add .
git commit -m "descriptive message"
git push origin feat/your-feature

# Open PR (always use gh CLI to avoid upstream base issue)
gh pr create --base master --head feat/your-feature --title "your title"

# After merge, clean up
git checkout master
git pull origin master
git branch -d feat/your-feature
git push origin --delete feat/your-feature
```

### VS Code setup
- Install WSL extension (Microsoft)
- Connect to WSL: Ctrl+Shift+P -> "WSL: Connect to WSL"
- Open repo: `code ~/magi` from WSL terminal
- Claude Code panel: click Spark icon in sidebar
- Run `/init` in Claude Code on first open in a new repo

## Architecture Reference

### Naming Conventions
- Machine hostname: `nerv`
- Repo/stack: `magi`  
- Standard user: `shinji` (UID 1002)
- Admin user: `gendo` (UID 1000) — owns Docker, containers, config files
- Domain: `geo-front.net` (Cloudflare)
- Tailscale network: AT-Field
- Docker network: `nerv`

### Key Paths
- Repo: `/home/gendo/magi`
- Media: `/mnt/data/media/{movies,tv,anime,music}`
- Downloads: `/mnt/data/torrents/{movies,tv,anime}`
- Ratio building downloads: `/mnt/data/torrents/ratio-building`
- Drives: `/mnt/disk1`, `/mnt/disk2` (ext4, labels disk1/disk2), merged at `/mnt/data`. sdX names change between boots; use by-id and UUID.
- Samba share: `\\<tailscale-ip>\geofront` → `/mnt/data`

### Container UID Notes
- Most containers run as UID 1000 (gendo) via USER_ID=1000 in .env
- Exception: seerr runs as node:node (also UID 1000 in most Node images)
- Config dirs must be owned by UID 1000 for containers to write to them
- run `sudo chown -R 1000:1000 ~/magi/<service>` if permission errors occur
