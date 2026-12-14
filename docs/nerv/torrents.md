# PT ratio building and quality sizes

> Read before touching autobrr, qBittorrent limits or categories, PT settings or quality sizes. Split out of `CLAUDE.md` on 2026-12-13, text unchanged. `CLAUDE.md` keeps the rules that always apply.

## PT ratio building (autobrr)

Set up 2026-12-06 to build ratio on one PT by grabbing fresh freeleech releases.
- **The exact PT rules live in Vaultwarden, not here** (the repo is public): the notes of the PT login item in `services` hold the minimum seed time and ratio, the tracker-vs-client ratio caveat, the HnR warning threshold, the download-slot rule and the required IRC identification mechanism. Read them before changing any PT limit, filter or IRC setting.
- **PT rules that shape the setup:** seed every torrent to the PT's minimum seed time or ratio, whichever comes first, or it is a hit-and-run. A low ratio restricts download slots. DHT, PeX and Local Peer Discovery must be off.
- **IRC:** the PT IRC network in autobrr must use the identification mechanism the PT's rules require; the wrong one causes rapid connect/disconnect loops, which can get the account banned. The bot joins only the PT's announce channel; never add it to any other channel.
- **qBittorrent:** DHT, PeX and LPD are off globally. Global share limits are off. Category `pt-fl` saves to `/data/torrents/pt-fl` and carries the cleanup limits below. No arr watches it. Automatic torrent management is the default for new torrents, and the arr categories (`tv-sonarr`, `tv-sonarr-anime`, `radarr`, `radarr-anime`) save to their own `/data/torrents/<category>` folders.
- **autobrr:** filter `pt-freeleech` takes only that PT, freeleech only, 15–50 GB, 5 s delay, max 8 per day (rolling). Its action sends to qBittorrent in `pt-fl`, tag `autobrr`, with no ratio or seed limits. The qBittorrent client has rules on, max 1 active download.
- **autobrr fetches the `.torrent`** to check size before matching, because the announces do not carry it.
- **Keys:** the PT RSS key lives in Vaultwarden (`services` collection, PT item). The autobrr indexer only needs the RSS key, not the passkey or IRC key. If announces fail with an unregistered-passkey error, reset the passkey and RSS key on the site, update the vault, and update the autobrr indexer.
- **autobrr API keys:** `.env` `AUTOBRR_API_KEY` is the Homepage key (scopes `filters:write`, `lists:invoke` only). A second key, "autobrr agent" in Vaultwarden, has read/write on filters, indexers, IRC and download clients, and read on releases. Download clients, indexers and IRC return 403 with the Homepage key.
- **Cleanup is live (2026-12-06, T-0103):** qBittorrent's native share limits on the `pt-fl` category: ratio 1.05 OR 15840 min (264 h). Both carry margins over the PT's minimum: the tracker's ratio counts, not the client's, and it lags; seeding time keeps counting in the client if the tunnel drops. Freeleech torrents must be seeded back too (per the PT's rules). Mode MatchAny, action RemoveWithContent, inactive-seeding limit -1 (never use one: it would remove before the minimum seed time). Torrents inherit it through their own -2/Default limits, so autobrr's action must never set its own ratio/seed limits. Verify: `docker exec qbittorrent wget -qO- http://127.0.0.1:8080/api/v2/torrents/categories | jq '."pt-fl"'`. Never remove a `pt-fl` torrent by hand before the PT's minimum seed time or ratio is met. A torrent that is announcing fine must not be deleted to "fix" a key change; edit its tracker URL instead.
- **Metrics (T-0104):** an hourly gendo crontab line appends pt-fl totals to `~/backups/pt-metrics.csv`. Re-decide the 8/day cap after 72 h of data.
- **Storage runway:** with cleanup at 264 h, 8/day × ~24 GB average holds steady around 2 TB.

## Quality size ceilings

- The 1080p max sizes are listed in `docs/backlog.md` (set 2026-12-06 from real release samples).
- Sonarr measures size against the **episode's own runtime**, not the series runtime. For season packs it uses the summed runtime of the season's episodes. Measure samples the same way.
- Before changing a ceiling, sample real releases through the arr's interactive-search list endpoint (`GET /api/v3/release`). It lists results without grabbing. Never call grab or push endpoints while grab safety is in force.
- Profilarr v1 does not manage quality definitions here. If Profilarr v2 is set to sync later, check it does not overwrite these values.
