# Upgrades and image pinning

> Read before changing any image tag. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## Upgrades and image pinning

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
