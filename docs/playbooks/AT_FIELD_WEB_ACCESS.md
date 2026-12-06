# AT-Field web access

Owner decision, 2026-12-06 ET, T-0087. NERV web services use the AT-Field on every network, including home Wi-Fi. The AT-Field policy authorizes named users and devices. Authorized browsers open the arrs and qBittorrent without per-app login. Jellyfin and Vaultwarden keep their app authentication. Internal Docker integrations keep their backend URLs and credentials.

## Before scheduling cutover

- Review the effective tailnet policy in the Tailscale admin console. Grant TCP 80 and 443 to the intended principals and NERV destination only. Include approved device posture where applicable. Review all grants, ACLs, autogroups, device shares, subnet routes and exit-node paths for overlapping allows. An allow elsewhere still grants access. Add policy tests for an intended principal and a signed-in principal outside the grant. Preserve SSH, Samba, and DNS rules as separately authorized. Host status and a successful connection cannot prove the effective policy.
- Confirm `tailscale ip -4` is the address published in service DNS. Remove the AdGuard wildcard LAN rewrite or point it to the AT-Field address. Verify actual client answer paths, including with AdGuard on Wi-Fi. Current deployment uses A records only. Keep AAAA absent until native AT-Field IPv6 has its own authorized listener and acceptance matrix. Check for conflicting per-host overrides, rebinding filters, Serve/Funnel and public forwarding.
- Set `ATFIELD_BIND_IPV4`, `ATFIELD_SUBNET` (AT-Field CGNAT range only), `TRAEFIK_NERV_IP`, `NERV_SUBNET` and `NERV_DYNAMIC_RANGE` for the host. Check subnet overlap and ensure the Traefik address lies inside the subnet, outside the dynamic range and away from the gateway. Replacing the existing bridge requires a maintenance window. Stage and validate the prior Compose model with the former subnet and gateway for rollback.
- Verify the Docker firewall backend, ordinary bridge NAT, disabled direct routing, and active Tailscale network filtering. On Docker's iptables backend, stage a persistent, reviewed ingress rule at the start of `DOCKER-USER` for the post-DNAT Traefik address on TCP 80/443. It must drop forwarded connections entering on interfaces other than `tailscale0`. Docker may DNAT a packet addressed to a published IP even if it arrived on a different interface. Check host-local requests separately. If the firewall backend differs, validate equivalent rules before enabling passwordless access. Verify rules are installed before publication, survive Docker restarts, and do not affect VPN or internal service traffic. Confirm the publishing address exists when Traefik starts after boot and recovery.
- Snapshot Compose inputs, profiles, network options, the host firewall, AdGuard, and whole application config directories as appropriate. Keep prior images and credentials available. Observe storage and grab-safety gates in CLAUDE.md. Pause autoheal and Watchtower for recreation and suppress autobrr grabs before interrupting qBittorrent. Bring up Gluetun first, verify VPN health, then start qBittorrent. Keep arr RSS and download clients disabled during this work.

## Authentication during the window

The Compose settings for the existing Sonarr, Radarr and Prowlarr instances name only Traefik as a trusted forwarder and let the apps treat AT-Field IPv4 as local. Keep Forms and DisabledForLocalAddresses in place. Do not select External authentication. Check the active apps for allowed-host requirements and retain their Docker DNS names, service FQDNs, and healthcheck hosts if applying host allowlists. Gate any future Lidarr activation on the same checks.

After the network tests pass, use qBittorrent's localhost WebAPI to back up preferences and configure reverse-proxy support with exactly the static Traefik IP as the trusted proxy. Set the authentication subnet bypass to the AT-Field IPv4 range alone. Preserve the current password and localhost break-glass. Do not trust the whole Docker subnet. Authorized browser access includes the WebAPI requests the qBittorrent UI makes via Traefik. The same API on `vpn:8080` must still require credentials from other containers. The setting is an explicit runtime change after the ingress is proven. Keep credentials and full preference payloads outside logs and Git.

Traefik checks TCP source on both entrypoints and discards incoming forwarded headers from untrusted senders. The host filter and tailnet policy must both be effective before enabling the bypass. Docker-network membership and privileged access remain trusted operational boundaries. Keep untrusted workloads off the shared service bridge. Byparr is available by its Docker endpoint only. Jellyfin's LAN discovery ports are removed from this Compose configuration.

## Acceptance matrix

| Origin or check | Expected result |
| --- | --- |
| Authorized AT-Field client, on Wi-Fi | DNS A is the AT-Field IPv4. TLS valid, HTTP redirects to HTTPS. All active arrs and qBittorrent load without an app login using a fresh browser session. |
| Authorized AT-Field client, away from Wi-Fi | Same result, including with any supported exit-node DNS setup. |
| Signed-in device outside the permit | Tailnet policy test denies both ports and independent connection test fails. |
| Wi-Fi with AT-Field disabled, off-network without AT-Field, and direct requests to LAN IP | Web TCP 80/443 unreachable, including correct Host/SNI when tested against the LAN IP and routed attempts to the AT-Field address. |
| Public, LAN and tailnet IPv6 | No web listener, published IPv6 port or service AAAA record in the IPv4-only rollout. Verify from a separate IPv6-capable client. |
| Trusted AT-Field browser | Vaultwarden and Jellyfin still prompt for credentials in a fresh session. Protected API routes reject unauthenticated calls. Apex dashboard and API paths are 404. |
| Docker backend client | App endpoint connectivity intact. Arr API rejects absent/invalid keys and succeeds with existing key. qBittorrent WebAPI at `vpn:8080` rejects no-cookie requests with and without forwarded headers and accepts existing credentials. Keep responses and logs sanitized. |
| Direct backend from a Wi-Fi or AT-Field client | Ports for arrs, qBittorrent, Jellyfin, Vaultwarden and Byparr are unreachable via host addresses or routed bridge addresses. Confirm no Funnel, alternative router, container port publication, or public port forward. |
| Controlled restart | Stable Traefik address, host ingress rules effective, valid TLS, backend connectivity and app authentication preserved. |
| Restoration checks | Homepage widgets, Seerr, Prowlarr and VPN/qBittorrent paths work. Confirm zero unintended grabs and unchanged cleanup policy. |

## Rollback

Disable qBittorrent's subnet bypass and clear the trusted proxy list before reverting any ingress restriction. Keep the current password. Pause grabs, preserve volumes, remove the candidate bridge and restore the previous validated Compose inputs and IPAM, then start services in storage/VPN order. Restore application settings from protected backups only where needed. Hold the AT-Field-only boundary during rollback. If the prior proxy configuration can publish to the LAN, keep the proxy stopped until an AT-Field-only binding and host ingress filter are restored. Retest direct backend authentication, DNS and permitted access before resuming normal automation.

## Stable image maintenance

Keep explicit versions or digests during restoration and steady state. Watch upstream releases and security advisories weekly and use a monthly maintenance window to advance to supported stable releases. Triage relevant critical advisories immediately and expedite a tested patch or mitigation. Use upstream release notes and official manifests. Review major migrations separately, retain complete config backups and rollback images, and validate Compose, auth, VPN, ingress and functional integration before deployment. Use Watchtower only for notifications on managed images once that policy is implemented, and review floating tags for both services and runtime add-ons. This policy does not install a scheduler or change live update behavior.
