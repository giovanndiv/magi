# Storage and hardware

> Read before touching disks, mounts, fstab, boot order or bulk file operations. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## Storage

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

## Hardware (inventoried 2026-12-05)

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

## Data Volume Layout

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

## Hardware-Specific Overrides

All hardware-specific changes (Intel UHD 630 VA-API devices for Jellyfin, group_add for render access, etc.) go in `docker-compose.override.yml`. Never modify `docker-compose.yml` directly for hardware concerns. Add the override to `COMPOSE_FILE` in `.env`:

```env
COMPOSE_FILE=docker-compose.yml:...:docker-compose.override.yml
```
