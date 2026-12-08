# Playbook: Upgrade Pinned Images

> This file is a spec written to **you, Claude Code**, as the executor. Read
> `CLAUDE.md` first (especially "Upgrades and image pinning" and "Grab safety"),
> then follow these steps in order. Stop and escalate to the human at every point
> marked **STOP**. Upgrades of stateful images can run one-way database
> migrations, so the backup and rollback steps are not optional.

## Purpose and cadence

Almost every image is pinned (PRs #54, #65). Watchtower does not move pinned tags,
so nothing upgrades unless this playbook is run. Renovate (`.github/renovate.json`)
proposes the bumps as PRs; it never merges or deploys.

| Rhythm | What happens |
|---|---|
| **Weekly** (advisory review, ~10 min) | Read the Renovate Dependency Dashboard issue ("MAGI update dashboard") and upstream security advisories for exposed services (Traefik, Vaultwarden, Jellyfin, Gluetun, the arrs). Decide if anything is a security fix that cannot wait. No deploys. |
| **Monthly window** (first Saturday) | Renovate opens the month's PRs. Deploy them with this playbook: the grouped stateless PR first, then stateful and critical-path PRs one at a time. |
| **Expedited** (security fix) | Tick the update's checkbox on the Dependency Dashboard to have Renovate open its PR now (or bump the tag by hand), then run this playbook outside the window. |

PR types Renovate opens, by label:

- `image-update` only: the **stateless images (monthly)** group. One deploy for all.
- `stateful`: holds a database or app state under `~/magi`. One PR per image. Full
  backup and rollback steps apply.
- `critical-path`: Traefik (ingress), Gluetun (two tunnels on one image: `vpn` for
  qBittorrent, `vpn-exit` for the `tailscale-vpn` exit node) or `tailscale/tailscale` (the exit node; also
  `stateful`, its `./tailscale-vpn/state` holds the node key).
- `major`: always its own PR. **STOP** for the human's go/no-go before step 4.

Images on moving tags (`:latest`, `:release`, `:stable`) get no Renovate PRs; pin
them first (CI's compose-lint baseline lists them).

## Preconditions

- On nerv, in `~/magi`, clean tree on `master`, up to date with origin.
- `docker compose config --quiet` succeeds. If it fails, fix that first.
- Enough free space on the NVMe for the backup: `df -h ~` vs `sudo du -sh ~/magi/<service>`.
- Not during a storage rebuild or while the human is away from the machine for a
  critical-path upgrade (Traefik or Gluetun failing cuts off remote access or
  downloads).

## Steps (one image at a time; a grouped PR is one image set)

### 1. Identify what changes

From the PR diff, note for each service: image, **current** tag, **target** tag,
and every service sharing the image (e.g. `sonarr` and `sonarr-anime`,
`radarr` and `radarr-anime`). Record what is running now:

    docker inspect --format '{{.Name}} {{.Config.Image}} {{.Image}}' <container>

If the running image differs from the tag in `master`, **STOP**: the server has
drifted and that must be explained first.

### 2. Read the release notes

Read every release between current and target, not only the target: the upstream
app's notes (linked in the PR body) and, for linuxserver images, the
`linuxserver/docker-<app>` release notes. Look for breaking changes, config or
environment changes, one-way database migrations, minimum-version jumps, and
dropped architectures. Summarise them for the human in a few lines.

**STOP** if it is a major version, mentions a one-way migration, or changes
config the stack relies on (URL base, auth, ports, healthcheck endpoint). Get an
explicit go.

### 3. Verify the target exists

    docker manifest inspect <image>:<target-tag> >/dev/null && echo ok

For an `@sha256` pin, check the digest the PR proposes matches the current tag:

    docker buildx imagetools inspect <image>:<tag>

### 4. Pull the target and keep the rollback image

    docker pull <image>:<target-tag>
    docker image inspect <image>:<current-tag> >/dev/null 2>&1 || docker pull <image>:<current-tag>

Both must be present locally before anything stops.

### 5. Grab safety (arrs, autobrr, qBittorrent, Gluetun)

If the upgrade stops qBittorrent or Gluetun, or starts an arr or autobrr while
qBittorrent may be unavailable, apply CLAUDE.md "Grab safety" first: autobrr
filters disabled and container stopped; for Sonarr/Radarr with the app stopped,
`rsssyncinterval=0` and `UPDATE DownloadClients SET Enable=0`. Note the Prowlarr
ReleaseGrabbed count now so it can be compared afterwards.

### 6. Back up the whole config directory (stateful images)

Stop every container using the image, then copy the whole directory. Never copy a
`.db` without its `-wal` and `-shm`; copying the directory with the app stopped
covers that.

    docker compose stop <service> [<service-anime>]
    STAMP=$(date +%Y%m%d)-<current-tag>
    sudo mkdir -p ~/backups/upgrades
    for d in <service> [<service-anime>]; do
      sudo cp -a ~/magi/$d ~/backups/upgrades/$d-$STAMP
    done

Back up **every** instance that uses the image: `sonarr-anime` and `radarr-anime`
have their own config directories and their own databases, and they migrate too.
Verify each copy (`sudo du -sh` source and copy, and the `.db`/`-wal` files are present).
Subdirectory services keep their data under their own folder (e.g.
`~/magi/vaultwarden/`).

### 7. Pause autoheal for migrations

If step 2 found a database migration, or the app is Jellyfin or an arr on a minor
or major bump:

    docker stop autoheal

Autoheal runs with `AUTOHEAL_CONTAINER_LABEL=all` and kills a container that
turns unhealthy mid-migration.

### 8. Deploy

Merge the PR (see CLAUDE.md git workflow), then on nerv:

    cd ~/magi && git pull origin master
    docker compose up -d <service> [<service-anime>]
    docker compose logs -f <service>

Watch until the app reports it is up (arrs: "Startup complete"; Jellyfin: the
startup completes and the web UI answers). Then:

    docker inspect --format '{{.State.Health.Status}} {{.State.Health.FailingStreak}}' <container>

must read `healthy 0`. Only then `docker start autoheal`.

### 9. Verify function, not just health

- **Arrs / Prowlarr:** UI loads at its subdomain; System → Status shows the
  target version; Prowlarr indexers and the arr's download client **Test** pass
  (Test does not grab). Never call grab or push endpoints while grab safety is
  in force.
- **Jellyfin:** browse a library, play one item, force one transcode (QSV still
  works).
- **qBittorrent / Gluetun:** `vpn` and `vpn-exit` healthy, each exit IP is the VPN's
  (`docker exec vpn wget -qO- https://ipinfo.io/ip`, same for `vpn-exit`),
  qBittorrent UI reachable. Restart order: vpn → qbittorrent, vpn-exit → nerv-vpn-ts.
- **tailscale-vpn (exit node):** `nerv-vpn` online in the AT-Field admin, container
  `healthy`, then the exit-node leak test from CLAUDE.md (client on `nerv-vpn` shows
  the VPN IP and non-ISP DNS). Also run this after a Gluetun upgrade: it lives in
  `vpn-exit`'s network namespace.
- **Traefik:** every subdomain answers with the wildcard certificate; re-run the
  AT-Field acceptance matrix (`docs/playbooks/AT_FIELD_WEB_ACCESS.md`).
- **Vaultwarden:** log in, open an item; run the backup container once.
- **Others:** UI loads and the homepage widget shows data.

### 10. Re-enable grabs

In the CLAUDE.md order: clear pending releases, enable the download client, set
RSS back (Sonarr 15, Radarr 30), re-enable autobrr filters. Confirm the Prowlarr
ReleaseGrabbed count did not move during the window.

### 11. Record and clean up

Add a line to `docs/backlog.md` (Done) with service, old → new tag and anything
notable. Keep the backup until the next monthly window, then delete it.

## Rollback

    docker compose stop <service> [<service-anime>]
    for d in <service> [<service-anime>]; do
      sudo mv ~/magi/$d ~/magi/$d.failed-$(date +%Y%m%d)
      sudo cp -a ~/backups/upgrades/$d-$STAMP ~/magi/$d
    done
    git revert <merge-commit> && git push origin master   (via a PR, per CLAUDE.md)
    docker compose up -d <service> [<service-anime>]

Restore the whole directory, never a single `.db`. After a one-way migration the
old image cannot read the new database, so image rollback without the directory
restore does not work. Pause autoheal during rollback too. **STOP** and report.

## Notes

- Renovate's schedule only limits when PRs are opened. Merging is always a human
  decision; nothing auto-merges.
- Images used by two services (`sonarr`/`sonarr-anime`, `radarr`/`radarr-anime`)
  are bumped together in one PR and deployed together.
- Immich's Postgres and Redis versions follow Immich's own release compose file;
  Renovate only proposes digest refreshes for them.
