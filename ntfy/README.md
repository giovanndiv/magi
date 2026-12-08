# ntfy

[ntfy](https://docs.ntfy.sh/) is the push channel for nerv alerts. The design, the
owner steps, the test plan and the rollback are in [`alerting/README.md`](../alerting/README.md).

- Profile `ntfy`; compose file `ntfy/docker-compose.yml` (listed in `COMPOSE_FILE`).
- Router `ntfy` carries `at-field-admin@docker`: owner devices only.
- Containers publish to `http://ntfy:80/<topic>` on the `nerv` network, never to
  `https://ntfy.geo-front.net` (a container calling a `*.geo-front.net` URL is blocked).
  Host processes (the alert script, smartd) use `https://ntfy.geo-front.net`.
- Config: `ntfy/server.yml` from `server.yml.example`, mode 600, gitignored. Users,
  topic ACLs and tokens are declared there (`auth-users`, `auth-access`,
  `auth-tokens`), with `auth-default-access: deny-all`.
- Data: `ntfy/cache/` (message cache) and `ntfy/lib/` (user database), both gitignored.
- Credentials: Vaultwarden org `magi`, collection `services`, item "ntfy nerv".

Pre-create before the first start (as the user that owns `~/magi`):

    mkdir -p ~/magi/ntfy/cache ~/magi/ntfy/lib
    install -m 600 ~/magi/ntfy/server.yml.example ~/magi/ntfy/server.yml   # then fill the placeholders
