# AT-Field web access

Owner decision, 2026-12-06 ET, T-0087. NERV web services use the AT-Field on every network, including home Wi-Fi. The AT-Field policy authorizes named users and devices. Authorized owner browsers open the arrs and qBittorrent without per-app login. Jellyfin and Vaultwarden keep their app authentication. Internal Docker integrations keep their Docker DNS URLs and credentials.

How it fits together:

- Traefik publishes TCP 80/443 only on the host's AT-Field IPv4 (`ATFIELD_BIND_IPV4`). There is no LAN or IPv6 listener.
- The tailnet policy decides which devices can reach that address at all.
- A host `DOCKER-USER` rule drops anything DNATed to Traefik from that address that did not arrive on `tailscale0`.
- Both Traefik entrypoints run the `at-field` IP allowlist (`ATFIELD_SUBNET`, the AT-Field CGNAT range) against the TCP peer, and ignore incoming forwarded headers.
- Two tiers: every router except Jellyfin (and the apex) also runs `at-field-admin`, limited to the owner's devices (`ATFIELD_ADMIN_SOURCERANGE`). Limited devices (tailnet tag `tag:limited`, e.g. a box at family) reach Jellyfin only, which keeps its own login. The admin list must include nerv's own AT-Field IPv4, or the host `bw` CLI loses Vaultwarden. Its `.env.example` placeholder blocks everything until filled in.
- Owner-only under the two tiers: Vaultwarden (both the `vaultwarden-ui` and `vaultwarden-ws` routers) and Seerr, as well as the arrs, qBittorrent, Homepage and the rest. A limited device cannot sync a Vaultwarden client or make Seerr requests. That is intended: limited devices get Jellyfin and nothing else.
- The arrs trust forwarded headers only from Traefik's fixed address (`TRAEFIK_NERV_IP`) and treat AT-Field CGNAT clients as local, so `DisabledForLocalAddresses` skips the login. qBittorrent does the same with its reverse-proxy and subnet-bypass settings.

Concrete values for nerv (addresses, the current subnet and gateway) live in the owner-private file `~/t0087/at-field-cutover-values.md` (mode 600, untracked). Never copy them into tracked files: gitleaks flags real AT-Field and LAN host addresses.

## Pre-cutover evidence (2026-12-06, throwaway containers, nothing live changed)

| What | How | Result |
| --- | --- | --- |
| Apex router status | Traefik 3.6.25 (the image running today, now pinned by digest-identical tag), same entrypoint flags and router labels, isolated network | `/` on the apex returns **418** from `noop@internal`. `/api/rawdata`, `/api/overview`, `/dashboard/` and any other path return **404**. HTTP returns **301** to HTTPS. From a source outside the allowlist, `/` and the HTTP redirect return **403**, and unrouted paths still return 404. A forged `X-Forwarded-For` from a non-allowlisted peer still gets 403. |
| Arr env mapping | Pinned Sonarr 4.0.20, Radarr 6.4.4, Prowlarr 3.1.0 with Forms + `DisabledForLocalAddresses`, with and without `<APP>__SERVER__TRUSTEDNETWORKS` and `<APP>__AUTH__TRUSTCGNATIPADDRESSES` | With the vars: trusted proxy + CGNAT `X-Forwarded-For` gets **200** (no login). Trusted proxy + public XFF gets **302 /login**, as do trusted proxy without XFF and an untrusted sender forging a CGNAT XFF. Without the vars every case gets 302. The API without a key gets 401 in all cases. The vars are read at runtime and are not written to `config.xml`. |
| qBittorrent bypass | Pinned qBittorrent image, settings as in step W9 below | Trusted proxy + CGNAT XFF gets **200** with no cookie. Public XFF, missing XFF, and another container forging a CGNAT XFF all get **403**. |
| Network IPAM change | Compose v5.8.0, throwaway project | A whole-project `up -d` silently recreates the network and every attached container. A targeted `up -d <svc>` refuses: "config has changed but it is still used by …: not recreated", then fails on the static IP. Use whole-project commands only. |
| Publishing to an absent address | Docker 29.10, throwaway container published on an unassigned IP | The container never starts: "failed to bind host port …: cannot assign requested address". See Boot order. |
| Host-originated requests | `curl https://<svc>.geo-front.net/` on nerv (today's binding, single tier) | Traefik sees the host's own AT-Field IPv4 as the source, which is inside the AT-Field range. Under the two tiers, Vaultwarden is an owner-only router, so nerv's own AT-Field IPv4 must also be inside `ATFIELD_ADMIN_SOURCERANGE`, or the `bw` CLI on nerv (server `https://vaultwarden.geo-front.net`) loses the vault. This was measured before the admin tier existed; step W8a re-proves it with a real `bw sync` after cutover. |

## Server-side hostname audit (review item 1)

`*.geo-front.net` resolves to the AT-Field IPv4 (public A record and MagicDNS). After cutover, a container that calls a service by FQDN reaches Traefik from a bridge address. That address is outside the allowlist (403), and the `DOCKER-USER` rule drops it before it gets there. Every server-side integration must use Docker DNS names (`http://sonarr:8989`, `http://vpn:8080`, …).

Audit command. It prints file names and match counts only, never values. `-a` makes grep search SQLite databases too:

    cd ~/magi
    PAT='geo-front\.net|<LAN-IP-escaped>|<ATFIELD-IP-escaped>'
    for d in adguardhome autobrr bazarr cleanuparr cross-seed gluetun homepage jellyfin profilarr prowlarr \
             qbittorrent radarr radarr-anime recyclarr seerr sonarr sonarr-anime vaultwarden; do
      [ -d "$d" ] && grep -rEacl --exclude-dir={logs,log,cache,Cache,metadata,MediaCover,Backups,backups,transcodes} \
        --exclude='*.log*' --exclude='*.txt' "$PAT" "$d" 2>/dev/null |
        while read -r f; do echo "$f matches=$(grep -Eao "$PAT" "$f" | wc -l)"; done
    done
    # Root-only files (adguardhome/conf, certs) are skipped; AdGuard does not call the services.

Result on 2026-12-06 (live config):

| Hit | Setting | Class | Action |
| --- | --- | --- | --- |
| `seerr/settings.json` | `main.applicationUrl`, `jellyfin.externalHostname`, `sonarr[0..1].externalUrl`, `radarr[0..1].externalUrl` | Browser-facing links. Seerr's server-side connections use `hostname` `jellyfin`/`sonarr`/`sonarr-anime`/`radarr`/`radarr-anime`. | None |
| `vaultwarden/vw-data/db.sqlite3` | Account email addresses on the domain | Data, not a call | None |
| `adguardhome/work/data/stats.db` | DNS query statistics | Data, not a call | None |
| No hits | Sonarr/Radarr/Prowlarr databases and `config.xml`, Bazarr, cross-seed, Homepage config, Jellyfin, autobrr, Profilarr, qBittorrent, Gluetun | No server-side FQDN or host-IP calls | None |
| Compose labels | `homepage.href=https://${*_HOSTNAME}` | Browser-facing | None |
| `homeassistant/docker-compose.yml` (not deployed) | `homepage.widget.url=https://${HOMEASSISTANT_HOSTNAME}` | **Server-side** (Homepage → Traefik). Would 403. | If Home Assistant is ever enabled, change it to its Docker name and port. |
| `joplin/docker-compose.yml` (not deployed) | `APP_BASE_URL` | Browser-facing base URL | None |
| nerv host | `bw` CLI server URL; crontab uses `docker exec … 127.0.0.1` | Host-originated, allowed (see evidence) | None |

Rerun the audit in preflight. Any new server-side hit blocks the cutover until it is switched to a Docker DNS name.

## Boot order: the AT-Field address must be bindable when Docker starts

Docker binds the published host address itself when it starts Traefik. If `tailscaled` has not yet put the AT-Field IPv4 on `tailscale0`, that bind fails with `cannot assign requested address`. Traefik then never starts, and the restart policy does not help: Docker documents that "a restart policy only takes effect after a container starts successfully". `tailscaled.service` is `Type=notify` and gives no "address assigned" signal that `After=` could wait on.

Options considered:

- **(a) `docker.service` drop-in with `After=tailscaled.service` and a wait loop for the address.** This makes the whole stack, including AdGuard DNS, Vaultwarden and Jellyfin, wait on the AT-Field at every boot. A timeout still leaves Traefik dead if Tailscale is slow or offline. It also does nothing for a later `docker compose up` while Tailscale is down.
- **(b) `net.ipv4.ip_nonlocal_bind=1`** (chosen). The kernel lets a socket bind an IPv4 address the host does not (yet) have. Docker's bind succeeds, and its DNAT rule matches on destination address, which needs no local address. When `tailscale0` comes up, traffic flows with no restart. This covers boot, `tailscaled` restarts and later recreates, and it never delays the rest of the stack. It fails closed: with no AT-Field address, nothing can reach the port. The setting is host-wide. Any local process may bind any IPv4 address, which on this single-purpose host grants no extra reach.
- **(c) Restart-policy retry.** Ruled out by the Docker documentation above.

File `/etc/sysctl.d/60-at-field-nonlocal-bind.conf` (also in `ansible/roles/docker`):

    # Managed by ansible (magi). Lets Docker publish Traefik on the AT-Field
    # IPv4 even when Docker starts before tailscaled assigns the address.
    net.ipv4.ip_nonlocal_bind = 1

Install (owner, sudo):

    printf '%s\n' '# Managed by ansible (magi). Lets Docker publish Traefik on the AT-Field' \
      '# IPv4 even when Docker starts before tailscaled assigns the address.' \
      'net.ipv4.ip_nonlocal_bind = 1' | sudo tee /etc/sysctl.d/60-at-field-nonlocal-bind.conf >/dev/null
    sudo sysctl -p /etc/sysctl.d/60-at-field-nonlocal-bind.conf
    sysctl net.ipv4.ip_nonlocal_bind                       # expect 1
    systemctl is-enabled systemd-sysctl.service             # applies sysctl.d at boot, before docker

Verify that it works without touching Tailscale. Before the sysctl this throwaway container fails, and with it the container starts. Remove it right after:

    docker network create atf-bind-net
    docker run -d --name atf-bind --network atf-bind-net -p 192.0.2.77:18080:80/tcp busybox sleep 20
    docker inspect atf-bind -f '{{.State.Status}}'          # expect running
    docker rm -f atf-bind; docker network rm atf-bind-net

No systemd unit changes, so `systemd-analyze verify` is not needed. The existing `/etc/systemd/system/docker.service.d/10-wait-for-data.conf` is untouched. Full proof is the next reboot with the owner present: after boot, `docker inspect traefik -f '{{.State.Health.Status}}'` should be `healthy`, and `ss -ltn` should show `<ATFIELD_BIND_IPV4>:443`.

Rollback: `sudo rm /etc/sysctl.d/60-at-field-nonlocal-bind.conf && sudo sysctl -w net.ipv4.ip_nonlocal_bind=0`.

## Host ingress filter (`DOCKER-USER`)

The Docker firewall backend on nerv is `iptables` (`iptables v1.8.11 (nf_tables)`, `docker info` → `Firewall Backend: iptables`). Docker's documentation says a port published to a specific host address "can be accessed via other host interfaces using direct routing to the host address" when IP forwarding is on, as it is here. That means a LAN machine with a static route to the AT-Field IPv4 via nerv's LAN address would be DNATed to Traefik. Traefik's allowlist would still refuse a non-CGNAT source, but the host rule closes the path. The rule matches the original destination with conntrack (Docker's documented `--ctorigdst` pattern). It only affects traffic DNATed from the AT-Field address, so container-to-container traffic and the VPN path are untouched. Host-originated traffic does not traverse `FORWARD`.

Persistence: ufw is already the host firewall and loads `/etc/ufw/after.rules` with `iptables-restore` at boot, before Docker. On `ufw reload` the declared chain is re-declared and refilled, so the block is idempotent. Docker creates `DOCKER-USER` as "a placeholder for user-defined rules" and jumps to it from `FORWARD`. It does not populate it.

Owner, sudo (substitute the two literal addresses from the values file):

    B=~/backups/at-field-cutover.<stamp>             # from the backup step
    sudo cp -a /etc/ufw/after.rules "$B/after.rules.orig"
    sudo grep -q 'BEGIN MAGI AT-FIELD INGRESS' /etc/ufw/after.rules || sudo tee -a /etc/ufw/after.rules >/dev/null <<'EOF'

    # BEGIN MAGI AT-FIELD INGRESS (PR #66)
    # Drop connections DNATed from the AT-Field IPv4 to Traefik unless they arrived on tailscale0.
    *filter
    :DOCKER-USER - [0:0]
    -A DOCKER-USER -d <TRAEFIK_NERV_IP>/32 -p tcp -m multiport --dports 80,443 -m conntrack --ctorigdst <ATFIELD_BIND_IPV4>/32 ! -i tailscale0 -j DROP
    COMMIT
    # END MAGI AT-FIELD INGRESS
    EOF
    sudo ufw reload
    sudo iptables -S DOCKER-USER                     # expect exactly the one DROP rule
    sudo iptables -S FORWARD | grep -n DOCKER-USER   # Docker's jump present
    sudo ufw reload && sudo iptables -S DOCKER-USER | grep -c DROP   # still 1 (idempotent)

Rollback: `sudo cp -a "$B/after.rules.orig" /etc/ufw/after.rules && sudo ufw reload && sudo iptables -F DOCKER-USER`. The final flush is needed because a reload re-declares only what is in the file.

Optional negative test from a Linux LAN machine without Tailscale: `sudo ip route add <ATFIELD_BIND_IPV4>/32 via <nerv LAN IP>`, then `curl -m5 -k https://<ATFIELD_BIND_IPV4>/` should time out, and the counter in `sudo iptables -L DOCKER-USER -v` should go up. Remove the route afterwards.

## Tailnet policy (owner, Tailscale admin console)

Two tiers, enforced in two places:

- **Owner devices** (the owner's login): full access to nerv, including TCP 80 and 443.
- **`tag:limited`** (for example a TV box at family): one grant only, `tcp:443` to nerv's AT-Field address (`{"src": ["tag:limited"], "dst": ["nerv"], "ip": ["tcp:443"]}`, with `nerv` defined in `hosts` as the AT-Field IPv4). Nothing else on nerv: no 80, SSH, Samba or DNS. No exit-node use unless the owner opts in later (a separate `autogroup:internet` grant, off by default; it cannot be limited to one exit node, so fix ufw scoping on `tailscale0` first).
- The tiers rely on both layers. The grant stops a limited device reaching anything but 443 on nerv. On 443, Traefik's `at-field` allowlist admits it (it is inside the AT-Field range), and `at-field-admin` then refuses every router except Jellyfin with 403. Neither layer alone separates the tiers: the grant cannot see hostnames, and Traefik cannot see tags.
- The draft policy, with `tests` for both tiers, is in the owner-private file `~/t0087/drafts/exit-nodes/D-tailnet-policy.hujson` (untracked, placeholders only; fill in from the values file and merge with the live policy, never replace it).

General review:

- In Access controls, grant TCP 80 and 443 on nerv only to the intended users and devices. Include device posture if used. Review every grant, ACL, autogroup, device share, subnet route and exit-node path for an overlapping allow: an allow anywhere still grants access. A policy that was never edited is allow-all.
- Add policy `tests` for an intended principal (accept `nerv:443`) and a signed-in principal outside the grant (deny `nerv:80`, `nerv:443`). Keep SSH, Samba and DNS rules as separately authorized.
- Confirm no Serve or Funnel (`tailscale serve status` and `tailscale funnel status` both showed "No serve config" on 2026-12-06).

## Cutover runbook

Placeholders: `<ATFIELD_BIND_IPV4>`, `<TRAEFIK_NERV_IP>`, `<LAN IP>`. Literal values are in `~/t0087/at-field-cutover-values.md`. **[OWNER]** marks steps that need the owner: sudo password, admin consoles, or devices.

Expected downtime: about 5–10 minutes for all web UIs and LAN DNS through AdGuard (whole-project down/up). Plan a 60-minute window including tests. Downloads are already paused by grab safety. Jellyfin playback in progress will drop.

### Day before, or at the start of the window (no service impact)

1. **[OWNER]** Review the tailnet policy as above. Install the sysctl (Boot order) and run its throwaway verify.
2. **[OWNER]** Install the `DOCKER-USER` block. This is safe before cutover because it only matches traffic DNATed from the AT-Field address. Today's `0.0.0.0` binding DNATs LAN-addressed traffic, which keeps working. Check that the AT-Field still works afterwards: from a tailnet device, `https://magi.geo-front.net` loads.
3. Preflight on nerv (read-only):

        tailscale ip -4                                    # == ATFIELD_BIND_IPV4 in the values file
        dig +short @1.1.1.1 sonarr.geo-front.net A         # == ATFIELD_BIND_IPV4; and no AAAA:
        dig +short @1.1.1.1 sonarr.geo-front.net AAAA      # empty
        docker network ls -q | xargs docker network inspect \
          --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'   # no overlap with NERV_SUBNET
        ip -4 route                                        # no overlap with LAN / AT-Field routes
        python3 -c 'import ipaddress as i; s,r,t=i.ip_network("<NERV_SUBNET>"),i.ip_network("<NERV_DYNAMIC_RANGE>"),i.ip_address("<TRAEFIK_NERV_IP>"); print("OK" if t in s and t not in r and r.subnet_of(s) else "BAD")'
        grep -nE "ipv4_address|subnet" docker-compose.yml */docker-compose.yml   # only nerv's ipam and Traefik; adguardhome uses its own 10.0.0.0/24
        sysctl net.ipv4.ip_nonlocal_bind                   # 1
        # The six .env values are ready in the values file: ATFIELD_BIND_IPV4, ATFIELD_SUBNET,
        # ATFIELD_ADMIN_SOURCERANGE, NERV_SUBNET, NERV_DYNAMIC_RANGE, TRAEFIK_NERV_IP.
        # ATFIELD_ADMIN_SOURCERANGE holds the owner devices' and nerv's own AT-Field /32s
        # (compare with `tailscale status`); never the 127.0.0.1/32 placeholder.
        docker pull ghcr.io/traefik/traefik:3.6.25          # digest must equal the running traefik image (sha256:3126…)
        cd ~/magi && docker compose config --services | sort > /tmp/svc; \
          docker ps --format '{{.Label "com.docker.compose.service"}}' | sort | diff - /tmp/svc && echo all-running-in-config
        # Rerun the hostname audit above: no new server-side hits.
        # Grab safety: each arr has 0 enabled download clients and RSS 0; Prowlarr ReleaseGrabbed since start = 0.

### Window

- **W1. Quiesce.**
  - Disable the autobrr filters in the UI (CLAUDE.md grab safety), then `docker stop autobrr`.
  - `docker stop autoheal watchtower`.
  - The arrs stay with download clients disabled and RSS 0 throughout.
- **W2. Backups** (`umask 077`):

        B=~/backups/at-field-cutover.$(date +%Y%m%d-%H%M); mkdir -p "$B"
        cd ~/magi && cp -a .env "$B/env" && git rev-parse HEAD > "$B/git-head"
        docker compose config > "$B/compose.rendered.yml"      # contains secrets; stays mode 600
        docker network inspect nerv > "$B/nerv-network.json"
        docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}' > "$B/containers.txt"
        crontab -l > "$B/crontab.txt"
        cp -a ~/backups/platform-adguard.L6E9/rewrite_list.json "$B/adguard-rewrite_list.json"  # or export again
        sudo iptables-save > "$B/iptables.rules"; sudo cp -a /etc/ufw "$B/etc-ufw"; sudo chown -R "$USER" "$B"   # [OWNER]

  To export the AdGuard rewrites again: AdGuard UI, Filters → DNS rewrites, or the API `GET /control/rewrite/list` with the admin credentials.
- **W3. Apply the config.**
  - Append the six values from the values file to `~/magi/.env`: `ATFIELD_BIND_IPV4`, `ATFIELD_SUBNET`, `ATFIELD_ADMIN_SOURCERANGE` (owner device AT-Field IPs as /32s, including nerv's own), `NERV_SUBNET`, `NERV_DYNAMIC_RANGE` and `TRAEFIK_NERV_IP`. They are harmless on the old compose.
  - Merge PR #66 (owner), then `git pull origin master`.
  - `docker compose config --quiet`. Any `${VAR:?}` error means a value is missing. Stop and fix.
- **W4. Stop everything.** `docker compose down`, without `-v`, which leaves volumes and bind mounts alone. Check that `docker network ls | grep -w nerv` is empty.
- **W5. Config snapshot while stopped:** `sudo tar -C ~/magi -czf "$B/configs.tgz" sonarr sonarr-anime radarr radarr-anime prowlarr qbittorrent letsencrypt seerr bazarr homepage autobrr` (about 1 minute). Restore whole directories only.
- **W6. Start everything except the paused three.** Compose orders vpn healthy before qbittorrent:

        docker compose up -d $(docker compose config --services | grep -vxE 'autoheal|watchtower|autobrr')
        docker network inspect nerv -f '{{range .IPAM.Config}}{{.Subnet}} {{.Gateway}} {{.IPRange}}{{end}}'
        docker inspect traefik -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'   # == TRAEFIK_NERV_IP
        ss -ltn | grep -E ':(80|443) '      # only <ATFIELD_BIND_IPV4>:80 and :443; no 0.0.0.0 or [::]
        docker ps --format '{{.Names}} {{.Status}}' | grep -v healthy   # wait until only non-healthcheck containers remain

- **W7. AdGuard rewrite** **[OWNER or API]**: change `*.geo-front.net` from `<LAN IP>` to `<ATFIELD_BIND_IPV4>`. Repoint rather than delete: the answer then stays local if the WAN or upstream DNS is down. Use the UI from a tailnet device (`https://dns.geo-front.net`), or the API `PUT /control/rewrite/update` with `{"target":{…old…},"update":{…new…}}`. Check with `dig +short @<LAN IP> sonarr.geo-front.net` (expect the AT-Field IPv4).
  - **Since 2026-12-07, tailnet devices no longer use this rewrite for `geo-front.net`:** Tailscale split DNS sends `geo-front.net` to `1.1.1.1` (Use with exit node on), and public Cloudflare DNS has the same wildcard to the AT-Field IPv4. Externally hosted subdomains (e.g. CASPER on Cloudflare) need only their Cloudflare record. Keep this rewrite as the local answer for clients that query AdGuard directly. If it is ever rolled back to the LAN IP, also remove the split-DNS nameserver.
- **W8. Acceptance matrix** (below), all rows except the qBittorrent no-login row.
- **W8a. `bw` through the admin tier.** On nerv, a real sync must succeed:

        S=$(bw unlock --passwordfile ~/.config/bw-service-pass --raw); bw sync --session "$S"; bw lock

  If it fails with a 403 (or `bw` reports it cannot reach the server), nerv's own AT-Field IPv4 is not in `ATFIELD_ADMIN_SOURCERANGE`. Add its /32 (from `tailscale ip -4`) to the list in `.env`, run `docker compose up -d --force-recreate traefik`, and sync again.
- **W9. qBittorrent passwordless**, only after W8 passes. Use the localhost WebAPI inside the container, which `bypass_local_auth` allows:

        docker exec qbittorrent curl -s http://127.0.0.1:8080/api/v2/app/preferences > "$B/qbit-preferences-before.json"
        docker exec qbittorrent curl -s -w '%{http_code}\n' --data-urlencode 'json={"web_ui_reverse_proxy_enabled":true,"web_ui_reverse_proxies_list":"<TRAEFIK_NERV_IP>","bypass_auth_subnet_whitelist_enabled":true,"bypass_auth_subnet_whitelist":"<ATFIELD_SUBNET>"}' \
          http://127.0.0.1:8080/api/v2/app/setPreferences      # expect 200
        docker exec qbittorrent curl -s http://127.0.0.1:8080/api/v2/app/preferences | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k:d[k] for k in ("web_ui_reverse_proxy_enabled","web_ui_reverse_proxies_list","bypass_auth_subnet_whitelist_enabled","bypass_auth_subnet_whitelist","bypass_local_auth")})'

  Keep the password and `bypass_local_auth` as break-glass. Never trust the whole Docker subnet. Then run the qBittorrent rows of the matrix.
- **W10. Resume.**
  - Start autobrr and confirm its qBittorrent client test passes, then re-enable its filters.
  - `docker start watchtower`.
  - Last, `docker start autoheal`, once `docker ps` shows every healthchecked container `healthy`.
  - Recheck grab safety: Prowlarr grabs since start.

### Rollback tiers

- **R1. qBittorrent only.** Restore the before-values from `$B/qbit-preferences-before.json` (`web_ui_reverse_proxy_enabled`, `web_ui_reverse_proxies_list`, `bypass_auth_subnet_whitelist_enabled`, `bypass_auth_subnet_whitelist`) via the same localhost `setPreferences`. Always do this before any other tier.
- **R2. Ingress only (keeps the new network).**
  - Set `ATFIELD_BIND_IPV4=0.0.0.0` in `.env`, run `docker compose up -d traefik`, and restore the AdGuard rewrite to `<LAN IP>`.
  - This restores today's LAN plus AT-Field reachability, IPv4 only. It reopens LAN access against the owner decision, so it needs the owner's go at the time.
  - The arr env vars can stay: through Traefik they only trust CGNAT clients.
  - `ATFIELD_ADMIN_SOURCERANGE` keeps working on this tier (the admin middleware is still in the compose).
- **R3. Full.**
  - Do R1 and pause grabs (W1).
  - Restore the files: `cp "$B/env" ~/magi/.env`, then `git checkout <git-head from $B> -- docker-compose.yml`, or revert the merge on master.
  - Run `docker compose down && docker compose up -d $(…same exclusions…)`.
  - Check that the network is back to the literal subnet and gateway in the values file.
  - Restore the AdGuard rewrite to `<LAN IP>`.
  - Remove the ufw block and sysctl only if they cause a problem. Neither affects the old `0.0.0.0` binding. If the AT-Field binding is abandoned for good, remove both (rollback commands in their sections): the sysctl is host-wide and has no other purpose.
  - The six values, `ATFIELD_ADMIN_SOURCERANGE` included, may stay in `.env`: the old compose does not reference them.
  - Then do W10.
- **Config restore**, only if an app's settings were damaged: stop the app, restore its whole directory from `$B/configs.tgz`, then start it.

## Acceptance matrix

| Origin or check | Expected result |
| --- | --- |
| Authorized AT-Field phone on home Wi-Fi | DNS A is the AT-Field IPv4 (through AdGuard and MagicDNS). TLS is valid, and HTTP redirects to HTTPS (301). Sonarr, Sonarr Anime, Radarr, Radarr Anime and Prowlarr load without a login in a fresh private window. After W9, so does qBittorrent. |
| Authorized AT-Field phone on cellular | Same result. |
| Signed-in tailnet device outside the grant | The policy test denies both ports, and a real connection attempt fails. |
| LAN device without Tailscale (and the phone on Wi-Fi with Tailscale off) | `https://<svc>.geo-front.net` fails. `curl -k --resolve sonarr.geo-front.net:443:<LAN IP> https://sonarr.geo-front.net/` gets connection refused. Off-network without Tailscale also fails. |
| IPv6 | `ss -ltn` shows no `[::]:80/443`. No AAAA for service names. A request to nerv's public IPv6 on 443 from an outside IPv6 client is refused. |
| Apex and retired routes (from an AT-Field client) | `https://geo-front.net/` returns **418** (`noop@internal`). `/api/rawdata`, `/api/overview` and `/dashboard/` return **404**. |
| Arr negative test (non-allowlisted source through the trusted proxy) | `docker exec traefik wget -S -O /dev/null --header 'X-Forwarded-For: 203.0.113.7' http://sonarr:8989/ 2>&1 \| grep -E 'HTTP/\|Location'` shows **302** to `/login`. Repeat for `sonarr-anime:8990`, `radarr:7878`, `radarr-anime:7979` and `prowlarr:9696`. |
| Arr API without a key | `docker exec traefik wget -S -O /dev/null http://sonarr:8989/api/v3/system/status` gets 401. With the key, through the existing Homepage widgets, it works. |
| Vaultwarden and Jellyfin | Both still prompt for credentials in a fresh session from an owner device. |
| Limited tier (`tag:limited` device) | Jellyfin returns 200 or its login page. `sonarr`, `vaultwarden`, `seerr` and `magi` (Homepage) return **403**. Port 80 does not connect (the grant is `tcp:443` only). |
| Owner tier (owner device) | Every router answers as before: the arrs, qBittorrent, Homepage, Seerr, Vaultwarden, Jellyfin, AdGuard. No 403. |
| Host `bw` (W8a) | `bw sync` on nerv succeeds through the admin tier. |
| Admin list fails closed | Temporarily set `ATFIELD_ADMIN_SOURCERANGE=127.0.0.1/32` in `.env` and run `docker compose up -d --force-recreate traefik`. An owner router (for example `sonarr`) returns **403** from an owner device, and Jellyfin still answers. Restore the real value and force-recreate Traefik again, then recheck the owner row. |
| qBittorrent from other containers | `docker exec traefik wget -S -O /dev/null http://vpn:8080/api/v2/app/version` gets 403, with or without `--header 'X-Forwarded-For: …'` of a CGNAT address, because Traefik is not the peer on this path. Valid credentials still work: the arr client tests and the autobrr client test pass, and the Homepage widget shows data. |
| Container calling an FQDN | `docker run --rm --network nerv busybox wget -T5 -qO- https://sonarr.geo-front.net/` fails (timeout or 403). This is expected. The audit shows no live integration does this. |
| Host-originated | `bw sync` on nerv works. A request from nerv to its own AT-Field address is DNATed in `OUTPUT` and keeps the AT-Field source (measured 2026-12-06, before the admin tier: Sonarr saw a non-local client), so it passes the `at-field` allowlist, and `at-field-admin` too as long as nerv's /32 is in `ATFIELD_ADMIN_SOURCERANGE`. If a host-side check ever gets 403, the source was rewritten to the bridge gateway: check from a tailnet device or with `docker exec` instead. |
| Direct backend ports | From a LAN or AT-Field client, the arr, qBittorrent, Jellyfin, Vaultwarden and Byparr ports on the host's LAN and AT-Field addresses are refused. Only 80/443 on the AT-Field address answer. No Funnel. |
| Controlled restart | `docker restart traefik`: same address, rules still in `DOCKER-USER`, TLS valid, matrix spot-check passes. At the next owner-present reboot: Traefik healthy with the AT-Field listener (boot-order proof). |
| Restoration checks | Homepage widgets, Seerr, Prowlarr app sync, VPN and qBittorrent egress all work. Zero unintended grabs. The qBittorrent cleanup policy is unchanged. Samba over the AT-Field is unaffected. |

## Owner device IP drift

`ATFIELD_ADMIN_SOURCERANGE` holds /32s of specific device AT-Field IPs. An address normally stays with a device, but a device that is removed and re-added, re-authenticated as a new node, or replaced gets a new address, and then silently loses the admin tier (every router except Jellyfin returns 403).

- Check: `tailscale status` on nerv lists every peer with its AT-Field IPv4 (`tailscale ip -4` gives nerv's own). Compare with the list in `.env` (`grep ATFIELD_ADMIN_SOURCERANGE ~/magi/.env`).
- Update: edit `ATFIELD_ADMIN_SOURCERANGE` in `~/magi/.env` (comma-separated /32s, nerv's own included), then `docker compose up -d --force-recreate traefik`. The value is a label on Traefik, so a plain restart does not pick it up. Rerun the owner and `bw` rows of the matrix.
- Remove a retired device's /32 at the same time. Never widen the list to the whole AT-Field range: that removes the limited tier.

## Stable image maintenance

Keep explicit versions or digests during restoration and steady state. Watch upstream releases and security advisories weekly and use a monthly maintenance window to advance to supported stable releases. Triage relevant critical advisories immediately and expedite a tested patch or mitigation. Use upstream release notes and official manifests. Review major migrations separately, retain complete config backups and rollback images, and validate Compose, auth, VPN, ingress and functional integration before deployment. The arr AT-Field settings are environment variables, so recheck the arr negative test above whenever an arr image is bumped. Traefik is pinned to `3.6.25` (digest-identical to the image running on 2026-12-06), so Watchtower cannot change it unattended. Recheck the apex and allowlist rows of the matrix whenever the pin is bumped.
