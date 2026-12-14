/* ==========================================================================
   MAGI // NERV theme for Homepage (v2.9.x): status strip and favicon.
   --------------------------------------------------------------------------
   Adds a fixed strip across the top of the page with an original MAGI glyph
   (three linked hexagons, drawn here from scratch) and three node lamps that
   summarise what Homepage is already showing:

     MELCHIOR-1  containers  red if any card shows exited/unhealthy/dead/
                             restarting/not found, or the Docker API errors
     BALTHASAR-2 service APIs red if any service widget shows an API error
     CASPER-3    monitors    red if any ping / site monitor reports down

   Read-only: it only inspects the page Homepage has rendered. It makes no
   network requests. The strip is appended to <body>, outside React's tree,
   so re-renders never remove it.

   Until the first container status has loaded, the lamps show SYNC (amber)
   instead of a false green. After 20 s they evaluate anyway, so a page with
   no container-linked cards still settles.

   The selectors below match Homepage v2.9.1 markup (including Tailwind colour
   classes). Re-check them whenever the homepage image pin is bumped: if they
   stop matching, the lamps stay green without any error.
   ========================================================================== */
(function () {
  "use strict";
  if (window.__magiTheme) return;
  window.__magiTheme = true;

  var SVG_NS = "http://www.w3.org/2000/svg";

  // Three hexagons in a triangle, joined at the centre. Original artwork.
  function glyphMarkup(stroke, fill) {
    var hex = function (cx, cy, r) {
      var pts = [];
      for (var i = 0; i < 6; i++) {
        var a = (Math.PI / 3) * i + Math.PI / 6;
        pts.push((cx + r * Math.cos(a)).toFixed(2) + "," + (cy + r * Math.sin(a)).toFixed(2));
      }
      return '<polygon points="' + pts.join(" ") + '"/>';
    };
    return (
      '<svg xmlns="' + SVG_NS + '" viewBox="0 0 64 64">' +
      '<g fill="none" stroke="' + stroke + '" stroke-width="3" stroke-linejoin="round">' +
      '<path d="M32 36 L32 18 M32 36 L17 45 M32 36 L47 45" stroke-opacity="0.6"/>' +
      "</g>" +
      '<g fill="' + fill + '" stroke="' + stroke + '" stroke-width="3" stroke-linejoin="round">' +
      hex(32, 15, 11) + hex(15, 46, 11) + hex(49, 46, 11) +
      "</g>" +
      '<circle cx="32" cy="36" r="3.5" fill="' + stroke + '"/>' +
      "</svg>"
    );
  }

  function setFavicon() {
    var href = "data:image/svg+xml," + encodeURIComponent(glyphMarkup("#ff8a1c", "#1a0d24"));
    var links = document.querySelectorAll('link[rel~="icon"]');
    if (!links.length) {
      var l = document.createElement("link");
      l.rel = "icon";
      document.head.appendChild(l);
      links = [l];
    }
    for (var i = 0; i < links.length; i++) {
      links[i].type = "image/svg+xml";
      links[i].removeAttribute("sizes");
      links[i].href = href;
    }
  }

  var NODES = [
    { key: "melchior", label: "MELCHIOR-1", short: "M1", title: "Containers" },
    { key: "balthasar", label: "BALTHASAR-2", short: "B2", title: "Service APIs" },
    { key: "casper", label: "CASPER-3", short: "C3", title: "Monitors" },
  ];

  function buildStrip() {
    var strip = document.createElement("div");
    strip.id = "magi-strip";
    strip.setAttribute("role", "status");
    strip.setAttribute("aria-label", "MAGI system status");

    var glyph = document.createElement("span");
    glyph.className = "magi-glyph";
    glyph.setAttribute("aria-hidden", "true");
    glyph.innerHTML = glyphMarkup("#ff8a1c", "rgba(255,138,28,0.12)");
    strip.appendChild(glyph);

    var title = document.createElement("span");
    title.className = "magi-title";
    title.textContent = "MAGI";
    strip.appendChild(title);

    var sub = document.createElement("span");
    sub.className = "magi-sub";
    sub.textContent = "NERV HQ // GEO-FRONT";
    strip.appendChild(sub);

    var spacer = document.createElement("span");
    spacer.className = "magi-spacer";
    strip.appendChild(spacer);

    NODES.forEach(function (n) {
      var el = document.createElement("span");
      el.className = "magi-node";
      el.id = "magi-node-" + n.key;
      el.setAttribute("data-short", n.short);
      el.setAttribute("data-state", "sync");
      var t = document.createElement("span");
      t.textContent = n.label;
      el.appendChild(t);
      el.title = n.title + ": synchronising";
      strip.appendChild(el);
    });

    var clock = document.createElement("span");
    clock.className = "magi-clock";
    strip.appendChild(clock);

    document.body.appendChild(strip);
    document.documentElement.classList.add("magi-strip-on");
    return clock;
  }

  function count(selector) {
    return document.querySelectorAll(selector).length;
  }

  function evaluate() {
    var containers = count(
      '[class*="docker-status-unhealthy"],[class*="docker-status-exited"],' +
        '[class*="docker-status-dead"],[class*="docker-status-restarting"],' +
        '[class*="docker-status-not-found"],[class*="docker-status-error"]'
    );
    // Homepage renders a widget API failure as <details><summary class="... bg-rose-900/80 ...">
    var apis = count('.service-card details > summary[class*="bg-rose-900"]');
    var monitors = count(
      '.ping-status [class*="rose-500"],.site-monitor-status [class*="rose-500"],' +
        '.service-ping [class*="rose-500"],.service-site-monitor [class*="rose-500"]'
    );
    return { melchior: containers, balthasar: apis, casper: monitors };
  }

  var startedAt = Date.now();
  var synced = false;

  // Synced once any container status has left its initial "unknown" label,
  // or after 20 s if nothing on the page is linked to a container.
  function isSynced() {
    if (synced) return true;
    var loaded = document.querySelector('.docker-status:not([class*="docker-status-unknown"])');
    synced = !!loaded || Date.now() - startedAt > 20000;
    return synced;
  }

  function update(clock) {
    var ready = isSynced();
    var res = ready ? evaluate() : null;
    NODES.forEach(function (n) {
      var el = document.getElementById("magi-node-" + n.key);
      if (!el) return;
      if (!ready) return;
      var bad = res[n.key];
      el.setAttribute("data-state", bad ? "alert" : "ok");
      el.title = n.title + (bad ? ": " + bad + " alert" + (bad === 1 ? "" : "s") : ": nominal");
    });
    if (clock) {
      var d = new Date();
      var pad = function (v) {
        return (v < 10 ? "0" : "") + v;
      };
      clock.textContent = pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
    }
  }

  function start() {
    // Only theme the dark dashboard (settings.yaml fixes theme: dark).
    setFavicon();
    var clock = buildStrip();
    update(clock);
    setInterval(function () {
      update(clock);
    }, 1000);
    // Next.js may re-insert its own favicon on navigation; re-apply once settled.
    setTimeout(setFavicon, 3000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
