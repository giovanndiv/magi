# Networking, DNS and exit nodes

> Read before touching Traefik, DNS, AdGuard, Tailscale, Gluetun or any published port. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## Networking

All containers share the `nerv` Docker network. Traefik routes all external traffic via subdomain routing — each service gets its own subdomain (e.g., `sonarr.geo-front.net`, `radarr.geo-front.net`). Homepage is served at `magi.geo-front.net`. A wildcard TLS certificate (`*.geo-front.net`) is issued via the Cloudflare DNS challenge so all subdomains share a single cert.

**AT-Field web access (owner decision, 2026-12-06 ET).** Use the AT-Field even on home Wi-Fi; there is no LAN web access. Traefik publishes TCP 80/443 only on the host AT-Field IPv4 (`ATFIELD_BIND_IPV4`). The tailnet policy grants authorized devices access, a host `DOCKER-USER` rule drops AT-Field-addressed traffic that did not arrive on `tailscale0`, and both Traefik entrypoints allowlist the AT-Field range by TCP peer. Service DNS (public A record and the AdGuard `*.geo-front.net` rewrite) points to the AT-Field IPv4. The API/dashboard routes are retired. Traefik has a static address (`TRAEFIK_NERV_IP`) inside `NERV_SUBNET` and outside `NERV_DYNAMIC_RANGE`. Two tiers: all routers except Jellyfin also require `at-field-admin` (`ATFIELD_ADMIN_SOURCERANGE`, owner devices plus nerv's own AT-Field IP); `tag:limited` tailnet devices get Jellyfin only (tailnet grant `tcp:443` to nerv; Vaultwarden and Seerr are owner-only too). The cutover needs six `.env` values: `ATFIELD_BIND_IPV4`, `ATFIELD_SUBNET`, `ATFIELD_ADMIN_SOURCERANGE`, `NERV_SUBNET`, `NERV_DYNAMIC_RANGE`, `TRAEFIK_NERV_IP`. When an owner device is replaced or re-authenticated, update its /32 in `ATFIELD_ADMIN_SOURCERANGE` and force-recreate traefik. Samba and SSH are unaffected. AdGuard DNS (53 and 853) is also published on `ATFIELD_BIND_IPV4` only (2026-12-13), so devices off the AT-Field cannot use nerv for DNS.

Authorized owner browsers use the arr and qBittorrent UIs without individual logins. Vaultwarden and Jellyfin keep their application authentication. Docker clients must use Docker DNS names (`http://sonarr:8989`, `http://vpn:8080`) with API keys or qBittorrent credentials: a container calling a `*.geo-front.net` URL is blocked. Changing `nerv`'s IPAM needs a whole-project `docker compose down`/`up -d`; a targeted `up -d <svc>` refuses. See [AT-Field deployment and acceptance](../playbooks/AT_FIELD_WEB_ACCESS.md) for the runbook, tests and rollback.

**qBittorrent is special**: it runs on the `vpn` container's network (`network_mode: "service:vpn"`), so it can only reach the internet through the AirVPN WireGuard VPN via Gluetun. The VPN container must be healthy before qBittorrent starts. Anything that talks to qBittorrent (Homepage widgets, the arrs, autobrr, cross-seed) uses `http://vpn:8080`, never `http://qbittorrent:8080`.

**Never `docker restart vpn` on its own.** qBittorrent shares the vpn container's network namespace and is not reattached when vpn restarts, so it sits with no network until autoheal restarts it (~10 min). The same goes for `nerv-vpn-ts` (the AirVPN exit node, profile `exit-node`), which sits on its own tunnel, `vpn-exit`. Restart vpn, wait for it to be healthy, then restart qbittorrent; likewise vpn-exit, then nerv-vpn-ts. The daily cron does exactly this at 04:00 and 04:05 (see `docs/setup-runbook.md` §3.9).

## DNS on the AT-Field

- **Tailnet DNS (Tailscale admin console):** the global nameserver is AdGuard on nerv's AT-Field IP, with **Override DNS** on and **Use with exit node** on. Every tailnet device, including one using an exit node, gets ad blocking and `*.geo-front.net` resolution.
- **Split DNS for `geo-front.net` (2026-12-07):** a second Tailscale nameserver, `1.1.1.1` (custom), restricted to `geo-front.net`, with **Use with exit node** on. Tailnet devices resolve every `*.geo-front.net` name through public DNS, not AdGuard, so CASPER (Cloudflare-hosted) resolves even when nerv or AdGuard is down. Tested: CASPER loaded with AdGuard stopped. Public Cloudflare DNS holds a wildcard `*.geo-front.net` -> AT-Field IPv4, plus specific records for externally hosted sites (specific records win over the wildcard).
- **Adding a `geo-front.net` site:** hosted elsewhere (Cloudflare Workers/Pages, like CASPER): create its record in Cloudflare and nothing else. Hosted on nerv: no DNS record (the wildcard covers it); add Traefik labels per `docs/playbooks/ADD_SERVICE.md`. The AdGuard `*.geo-front.net` rewrite (and its `casper` A/AAAA pass-through exceptions, added 2026-12-07) now only affect clients that query AdGuard directly.
- **nerv itself** runs `tailscale set --accept-dns=false`. Otherwise nerv would depend on its own AdGuard for DNS.
- **Why "Use with exit node" is required:** Gluetun's resolver refuses `geo-front.net` answers (DNS rebinding protection: the answer is a private-range address). Without the tailnet nameserver, a device on nerv-vpn could not resolve the services.
- **Lesson (2026-12-07):** Docker containers copy the host resolver when they start. After any change to nerv's own DNS, restart the containers, or they keep a stale upstream and return SERVFAIL. Exclude vpn, vpn-exit, qbittorrent and nerv-vpn-ts from that restart: they use Gluetun's DNS and are not affected. Never run a blanket `docker restart $(docker ps -q)`; if vpn ever needs a restart, use the vpn → wait healthy → qbittorrent (and vpn-exit → wait healthy → nerv-vpn-ts) sequence above.
- **If nerv is down, tailnet devices lose DNS for everything except `geo-front.net` names** (those go to 1.1.1.1). Turn Tailscale off on the device until nerv is back. Warn the owner before planned maintenance.

## AT-Field exit nodes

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
