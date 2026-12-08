# Alerting (ntfy + Healthchecks.io)

Status: reviewed in a PR, **not deployed**. Nothing here runs until the owner steps below are done.

## Design

Three parts:

1. **ntfy, self-hosted** (`ntfy/`, profile `ntfy`, owner devices only through the AT-Field) is the only push channel. Apps that speak ntfy post to it directly. smartd posts through a run.d hook. Everything else comes from `nerv_alert.py`.
2. **Healthchecks.io, hosted (free Hobbyist plan)** is the dead-man switch. Nothing on nerv can report that nerv itself is down, so this part has to run off-box. It receives empty-body pings only and alerts by email.
   - `hb-nerv`: pinged by `nerv_alert.py` every 5 min.
   - `restic-local`: pinged by `hc-run.sh` around the 03:17 restic cron.
   - `vw-backup`: pinged by vaultwarden-backup's own `PING_URL_WHEN_*`.
3. **`nerv_alert.py`** is a read-only script run every 5 min by a systemd user timer as gendo. It checks what no app reports and handles dedup, debounce, quiet hours and a digest.

### Coverage

| Check | Source | Threshold | Level |
|---|---|---|---|
| nerv / network / Docker / alerter dead | Healthchecks.io `hb-nerv` | period 5 min, grace 15 min. `/fail` ping if ntfy can't be reached | email |
| **Local restic backup** (cron 03:17, `~/backups/restic-magi.log`) | `hc-run.sh` (start + exit code to `restic-local`), plus the script parsing the log | HC: cron `17 3 * * *`, grace 2 h; non-zero exit fails at once. Script: last run `ERROR` = crit, last `done` older than 26 h = warn, older than 50 h = crit | email / 5 |
| **Vaultwarden offsite backup** (cron `0 2 * * *`) | vaultwarden-backup `PING_URL_WHEN_SUCCESS` / `_FAILURE`, plus the script listing the rclone remote every 6 h | HC: cron `0 2 * * *`, grace 3 h. Script: newest file older than 30 h = warn, older than 54 h = crit; listing fails = warn | email / 4-5 |
| **Containers** | script | expected container not running (2 runs) = warn, or crit for traefik, adguardhome, vaultwarden, vpn, qbittorrent, ntfy; unhealthy = same levels; optional containers (`vpn-exit`, `nerv-vpn-ts`, profile `exit-node`) are checked only while they exist; any other running container unhealthy = warn | 4 / 5 |
| **Restart loops** | script (`docker events`) | 3 or more exits within 60 min = crit; every autoheal restart = info | 5 / 3 |
| **mergerfs pool** | script | `/mnt/data` not `fuse.mergerfs`, or `/mnt/disk1` not `ext4` = crit | 5 |
| **Disk free** | script | `/`: warn 85%, crit 93%. Pool: warn 85%, crit 95%. disk1: warn 90%, crit 97% | 4 / 5 |
| **disk1 + NVMe SMART** | smartd hook (immediate) + script (5 min, `-n standby` so a sleeping disk is not woken) | health FAILED or NVMe critical_warning = crit; health not reported = warn (unknown, never treated as failed); a disk in standby is reported ok; reallocated, pending or offline-uncorrectable > 0, CRC above baseline, NVMe media errors, wear >= 80%, temperature >= 55 C (HDD) / 70 C (NVMe) = warn | 5 / 4 |
| **VPN tunnels: `vpn` (qBittorrent) and `vpn-exit` (nerv-vpn-ts)** | script | Gluetun's own check (`/gluetun-entrypoint healthcheck`, as in compose) failing for 2 runs = crit. **Real HTTPS egress from the consumer** (`qbittorrent`, `nerv-vpn-ts`) failing for 2 runs = crit; this catches a stalled tunnel and a consumer left detached after its Gluetun restarted. Egress IP equal to the home IP = crit (leak). `vpn-exit` is skipped while the `exit-node` profile is off | 5 |
| qBittorrent connection | script | `firewalled` = warn, `disconnected` = crit | 4 / 5 |
| PT hit-and-run guard | script | a `pt-fl` torrent below the minimum seed time and ratio (264 h / 1.05, matching the category limits) in a stopped/error/missingFiles state = crit; stalledDL > 2 h = warn; no working tracker for 3 runs = warn | 5 / 4 |
| **AdGuard** | script | no answer for a general name on the AT-Field IPv4 = crit (every tailnet device uses AdGuard for everything except `geo-front.net`) | 5 |
| Public DNS / split DNS | script | `magi.geo-front.net` via 1.1.1.1 must equal nerv's AT-Field IPv4 = crit; AdGuard `*.geo-front.net` rewrite mismatch = warn | 5 / 4 |
| AT-Field / Traefik | script | `tailscale ip -4` empty = crit; HTTPS through Traefik on the AT-Field IPv4 for magi, vaultwarden `/alive` (crit), dns, jellyfin `/health`, ntfy `/v1/health`; 403 is reported as an allowlist problem | 4 / 5 |
| Certificate expiry | script | < 21 days = warn, < 10 days = crit (Traefik renews at 30 days); a certificate that fails verification (expired or wrong) = crit | 4 / 5 |
| App health | native ntfy connections (table below) | app-defined | 3-4 |

### Delivery rules

- **Dedup:** state in `~/.local/state/nerv-alert/state.json`. One message when a check turns bad. Repeats while bad: crit every 6 h, warn every 24 h. One `RESOLVED` on recovery. warn to crit is sent at once.
- **Debounce:** flappy checks (tunnels, containers, HTTP, DNS) need 2 bad runs in a row (10 min). Tracker status needs 3.
- **Quiet hours 23:00-07:00 America/New_York:** priority < 5 is held and sent as one digest after 07:00. Priority 5 always goes through.
- **Deadline:** checks run in parallel under a 150 s deadline (`run_deadline_s`). A check still running then (hung Docker, stalled network) is reported as timed out, and delivery and the heartbeat still happen, so a slow fault cannot turn into a false "nerv is dead".
- **Delivery failure:** the dedup state and the last-run time are rolled back, so the alerts (including autoheal events) retry next run, and the heartbeat pings `/fail`, so Healthchecks.io alerts off-box.
- **Privacy:** messages carry check names, percentages and counts only, never IPs, torrent or tracker names, URLs or secrets. Healthchecks.io gets empty bodies.
- **Volume target:** zero messages on a normal day.

### Native app connections (UI settings, no restart)

All use the **publisher** token (write-only, topic `nerv-alerts`) and the internal URL `http://ntfy:80`. Failures and health only, no grab/import chatter.

| App | Where | Enable |
|---|---|---|
| Sonarr, Sonarr Anime, Radarr, Radarr Anime | Settings > Connect > + > ntfy: Server Url `http://ntfy:80`, Access Token, Topics `nerv-alerts`, Priority High | On Health Issue (Include Health Warnings off), On Health Restored, On Manual Interaction Required |
| Prowlarr | Settings > Notifications > + > ntfy (same fields) | On Health Issue, On Health Restored |
| autobrr | Settings > Notifications > ntfy: `http://ntfy:80/nerv-alerts`, access token | IRC Disconnected, IRC Reconnected, Push Error |
| Watchtower | `WATCHTOWER_NOTIFICATION_URL=ntfy://ntfy:80/nerv-alerts?disabletls=yes&token=<TK_PUBLISHER>&priority=3`, `WATCHTOWER_NOTIFICATIONS_LEVEL=error` | Optional, later PR: the token would sit in the container env. Verify the shoutrrr URL form against the Watchtower docs before adding |

The ntfy connection "Test" button only posts a message. Under grab safety, do **not** press "Test" on any download client.

## Files

| File | Installed as |
|---|---|
| `nerv_alert.py` | run from the checkout: `~/magi/alerting/nerv_alert.py` |
| `alerting.example.json` | `~/magi/alerting/alerting.json` (gitignored; fill `<DISK1_SERIAL>`) |
| `nerv-alert.env.example` | `~/.config/nerv-alert/env` (mode 600) |
| `systemd/nerv-alert.{service,timer}` | `~/.config/systemd/user/` |
| `hc-run.sh` | run from the checkout; wraps the restic cron line |
| `smartd-run.d-20ntfy` | `/etc/smartmontools/run.d/20ntfy` (root 755) + `/etc/smartmontools/ntfy.env` (root 600) |
| `../ntfy/server.yml.example` | `~/magi/ntfy/server.yml` (mode 600, gitignored) |

## Owner steps

Do them in this order. The Healthchecks.io part already pays off on its own, before ntfy exists.
Every token, password and ping key goes into Vaultwarden (org `magi`, collection `services`, as hidden fields). Never put one in git, chat or argv.

### 0. Decisions (owner, 2026-12-07)

- **A1 Design:** approved: ntfy self-hosted, Healthchecks.io hosted, `nerv_alert.py`.
- **A2 Phone:** iPhone. Keep `upstream-base-url: https://ntfy.sh` (iOS instant push via ntfy.sh poll requests, which carry only a message ID and a topic hash).
- **A3 Lock-screen privacy:** accepted. Away from the AT-Field the banner says only "New message"; the content loads once Tailscale is on.
- **A4 "nerv is down" channel:** email only, from Healthchecks.io. A public ntfy.sh topic was declined.
- **A5 Quiet hours and thresholds:** quiet hours 23:00-07:00 America/New_York; the default thresholds in the coverage table.

### 1. Healthchecks.io (owner, about 10 min)

1. Sign up at https://healthchecks.io (Hobbyist, $0). Use the email address that "nerv is down" mails should reach.
2. Project Settings: create a **ping key** (slug URLs `https://hc-ping.com/<ping-key>/<slug>`). Create these checks, each with the slug shown:
   - `hb-nerv`: Simple, period 5 min, grace 15 min.
   - `restic-local`: Cron `17 3 * * *`, time zone America/New_York, grace 2 h.
   - `vw-backup`: Cron `0 2 * * *`, time zone America/New_York, grace 3 h.
3. Make sure the Email integration is attached to all three. Do not add a ntfy.sh integration (A4: email only).
4. In Vaultwarden, create the login item **"healthchecks.io nerv"**: the account email and password, plus the hidden field `HC_PING_KEY`.

### 2. ntfy (after this PR is merged; ADD_SERVICE playbook deploy loop)

1. Generate the secrets on nerv, interactively. Print nothing into logs or chat:
   - owner password hash: `docker run --rm -it binwiederhier/ntfy:v2.38.3 user hash`
   - a hash of a random, never-used password for `nerv-publisher`
   - two tokens: `docker run --rm binwiederhier/ntfy:v2.38.3 token generate`, run twice
2. In Vaultwarden, create the item **"ntfy nerv"**: username `owner` and its password, plus hidden fields `TK_OWNER_PHONE` and `TK_PUBLISHER`.
3. Create the directories and config:
   - `mkdir -p ~/magi/ntfy/cache ~/magi/ntfy/lib`
   - `install -m 600 ~/magi/ntfy/server.yml.example ~/magi/ntfy/server.yml`, then fill in the placeholders.
4. Update `.env` on the server:
   - add `NTFY_HOSTNAME=ntfy.${BASE_HOSTNAME}`
   - append `:ntfy/docker-compose.yml` to `COMPOSE_FILE`
   - add `ntfy` to `COMPOSE_PROFILES`
5. Validate and start:
   - `docker compose config >/dev/null`
   - `docker compose up -d ntfy`
   - wait until it reports `healthy`
6. Smoke test: `curl -sk --resolve ntfy.geo-front.net:443:$(tailscale ip -4) -o /dev/null -w '%{http_code}\n' https://ntfy.geo-front.net/v1/health` should print 200.

### 3. Phone

1. Install the ntfy app. Tailscale must be on.
2. Settings > Users: add server `https://ntfy.geo-front.net` with user `owner` and the password (or the owner token).
3. Subscribe to topic `nerv-alerts` on server `https://ntfy.geo-front.net`.
4. iOS: allow notifications and Time Sensitive. Optionally add a Focus exception so priority-5 alerts break through at night.

### 4. Script and timer (gendo, no sudo)

1. `install -d -m 700 ~/.config/nerv-alert`
2. `install -m 600 ~/magi/alerting/nerv-alert.env.example ~/.config/nerv-alert/env`, then fill `NTFY_TOKEN` (`TK_PUBLISHER`) and `HC_PING_KEY` straight from `bw get item ...`. Never echo them.
3. `cp ~/magi/alerting/alerting.example.json ~/magi/alerting/alerting.json` (gitignored; the example is the tracked template), then set `<DISK1_SERIAL>` (`ls /dev/disk/by-id/ | grep WUH721414`). When the disk2 replacement is installed, add its mount and SMART entries.
4. Dry run: `python3 -I ~/magi/alerting/nerv_alert.py --dry-run`. Expect 0 messages.
5. Install the timer:
   - `cp ~/magi/alerting/systemd/nerv-alert.* ~/.config/systemd/user/`
   - `systemctl --user daemon-reload`
   - `systemctl --user enable --now nerv-alert.timer`

### 5. Backup pings

- **restic:** the cron line is managed by Ansible (`gendo_cron_jobs`, "restic local backup" in `ansible/group_vars/all/vars.yml`), which this PR already changes to

      17 3 * * * /home/gendo/magi/alerting/hc-run.sh restic-local /home/gendo/bin/magi-local-backup.sh >> /home/gendo/backups/restic-magi.log 2>&1

  Edit `vars.yml`, then run the playbook (`ansible-playbook site.yml --tags host_services --check --diff -K` first), or edit the crontab to exactly the same line. **The live crontab line and the rendered `vars.yml` line must match byte-for-byte.** Take a crontab backup first (`crontab -l > ~/backups/crontab-gendo-$(date +%F).txt`).

  Order matters while the live line has no `#Ansible: restic local backup` marker: the cron module adopts an untagged line only if it is identical, otherwise it appends a second copy. The old unwrapped line would then also run at 03:17, the second run would fail on the backup lock and log `ERROR`, and the alert would fire. So either the marker is already there (the playbook has run since the cron adoption change), or replace the live line by hand with the exact line above **before** running the playbook. The `--check --diff` output must not add a second restic job line.

- **vaultwarden-backup:** add the following to `vaultwarden/backup.env` (mode 600):

      PING_URL_WHEN_SUCCESS=https://hc-ping.com/<ping-key>/vw-backup
      PING_URL_WHEN_FAILURE=https://hc-ping.com/<ping-key>/vw-backup/fail

  Then run `docker compose up -d --force-recreate vaultwarden-backup`.

  Note: the image prints the configured ping URLs into its startup log. That puts the ping key in `docker logs` and Dozzle, but only on nerv. Acceptable, because a ping key can only send pings. Rotate it in Healthchecks.io if a log ever leaves nerv.

### 6. smartd hook (sudo, owner present)

1. `sudo install -o root -g root -m 755 ~/magi/alerting/smartd-run.d-20ntfy /etc/smartmontools/run.d/20ntfy`
2. `sudo install -o root -g root -m 600 /dev/null /etc/smartmontools/ntfy.env`, then fill in `NTFY_URL=https://ntfy.geo-front.net/nerv-alerts` and `NTFY_TOKEN=<TK_PUBLISHER>`.

smartd.conf stays unchanged. The host resolves `ntfy.geo-front.net` through public DNS (the wildcard record points to the AT-Field IPv4).

The script needs only `sudo -n smartctl`, which `90-claude-storage` already allows. Keep `smartctl` for gendo if that drop-in is ever narrowed.

### 7. App connections

See the table above. Set them up in each app's UI; no restart is needed.

## Test plan (record results in the deploy notes)

| # | Test | Expected |
|---|---|---|
| T1 | anonymous publish: `curl -s -o /dev/null -w '%{http_code}' -d x https://ntfy.geo-front.net/nerv-alerts` | 403 |
| T2 | publish with the publisher token (header file, not argv) | phone shows it within about 10 s |
| T3 | read with the publisher token: `.../nerv-alerts/json?poll=1` | 403 (write-only) |
| T4 | phone on cellular with Tailscale off: open `https://ntfy.geo-front.net` | not reachable; the iOS banner says only "New message" |
| T5 | `nerv_alert.py --dry-run` | all checks ok, 0 messages |
| T6 | copy of alerting.json with `/` warn_pct 30 and crit_pct 40, run with `--ignore-quiet` | one priority-5 CRIT; a re-run sends nothing (dedup); restoring the config sends one RESOLVED |
| T7 | T6 with warn only, between 23:00 and 07:00 | nothing at night; one digest after 07:00 |
| T8 | `docker stop ntfy` for one run, then start it | `hb-nerv` gets `/fail` and an email arrives; the next run delivers the retried alert |
| T9 | `systemctl --user stop nerv-alert.timer` for 25 min | "hb-nerv is DOWN" email after 5 + 15 min; restarting gives "UP" |
| T10 | smartd `-M test` (see the hook header) | one test message per device, priority 3 |
| T11 | Sonarr Connect > ntfy > Test | the message arrives |
| T12 | next 02:00 and 03:17 runs | `vw-backup` and `restic-local` show success pings (restic with its duration) |
| T13 | `ps -ef` during a run and `systemctl --user cat nerv-alert` | no token or ping key on argv |
| T14 | tunnel stall without touching the tunnels: config copy with `egress_probe_url` set to `https://192.0.2.1/` (TEST-NET, unroutable), run `--dry-run` twice | both `tun:*:egress` crit on the second run |

## Rollback (each part on its own)

- **Script:**
  - `systemctl --user disable --now nerv-alert.timer`
  - `rm ~/.config/systemd/user/nerv-alert.*`
  - `systemctl --user daemon-reload`
  - delete `~/.config/nerv-alert` and `~/.local/state/nerv-alert`
- **restic ping:** restore the original crontab line.
- **smartd hook:** `sudo rm /etc/smartmontools/run.d/20ntfy /etc/smartmontools/ntfy.env`
- **ntfy:**
  - `docker compose stop ntfy && docker compose rm -f ntfy`
  - remove `ntfy` from `COMPOSE_PROFILES` and `COMPOSE_FILE`
  - `rm -rf ~/magi/ntfy/{cache,lib,server.yml}`
  - delete the app connections in each UI
- **Healthchecks.io:**
  - pause or delete the checks
  - remove `PING_URL_WHEN_*` from `backup.env`, then recreate vaultwarden-backup
- **Vaultwarden:** delete or rotate the "ntfy nerv" and "healthchecks.io nerv" items.
