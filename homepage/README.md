# Homepage

Dashboard at `magi.geo-front.net`. Services add themselves through Docker labels (`homepage.*`); the files here hold settings, information widgets and the theme.

## How the config files work

- Tracked templates live in `tpl/`. On start the container runs `cp -n /app/config/tpl/*.yaml /app/config`, which copies a template only if the live file does not exist yet.
- The live files (`homepage/*.yaml`, `custom.css`, `custom.js`) are gitignored. A `git pull` never changes them. After a template changes, copy it over the live file by hand.
- `{{HOMEPAGE_VAR_*}}` placeholders are filled in by Homepage at runtime from the container environment, so a copied template works as is.

## MAGI / NERV theme

- `tpl/settings.yaml`: dark theme, hairline cards, IBM Plex Mono for data, group order and icons.
- `tpl/custom.css`: the palette, GeoFront wallpaper under the hex grid, numbered group headings, cut-corner cards and red blinking tags for unhealthy containers.
- `tpl/custom.js`: favicon plus a fixed status strip with three lamps. MELCHIOR-1 covers containers, BALTHASAR-2 service widget API errors, CASPER-3 ping and site monitors. A lamp turns red when the dashboard already shows a problem of that kind. It reads the rendered page only and makes no requests.
- **English only:** the MELCHIOR-1 container lamp matches class names that Homepage builds from its translated status labels. With a non-English `language` in `settings.yaml` it stays green even when containers are down.
- Until the first container status loads (or 20 s pass), the lamps show amber SYNC rather than a false green.
- **When bumping the homepage image pin**, re-check the selectors in `custom.js` and `custom.css` (class names such as `docker-status-*`, `service-card`, `service-block`, and the Tailwind `bg-rose-900` / `rose-500` classes used for errors) against the new release. If they stop matching, the lamps stay green without any error and the styling quietly drops.
- The generated GeoFront wallpaper lives in `images/geofront.png`. Compose mounts it read-only under Homepage's public images directory. The remaining graphics are drawn in CSS and inline SVG.
- `custom.css` is served without authentication (`/api/config/custom.css`): keep secrets and internal URLs out of it.

### Apply or update the theme

For the first wallpaper deployment, run `docker compose up -d --no-deps homepage` from the stack root to pick up the image mount. Then back up the live files, copy the templates and reload the page:

    cd ~/magi/homepage
    mkdir -p ~/backups/homepage-pre-theme && cp settings.yaml custom.css custom.js ~/backups/homepage-pre-theme/
    cp tpl/settings.yaml tpl/custom.css tpl/custom.js .

If settings do not change after a reload, use the refresh icon at the bottom right of the dashboard, which clears Homepage's cached config.

Roll back by copying the three files back from `~/backups/homepage-pre-theme/`. The compose image mount can stay: it is read-only and harmless without the theme.
