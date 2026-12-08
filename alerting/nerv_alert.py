#!/usr/bin/env python3
"""nerv-alert: read-only health checks for what no app on nerv reports by itself.

Runs every 5 minutes from a systemd user timer (gendo). Problems go to the
self-hosted ntfy topic; every run then pings Healthchecks.io (hosted), which is
the dead-man switch: if nerv, Docker, the network or this script dies, no ping
arrives and Healthchecks.io alerts off-box after the grace time.

Read-only. It runs `docker exec <c> wget` against localhost APIs and public
echo endpoints, `docker ps/inspect/events/logs/exec printenv`, `sudo -n smartctl`
(read), statvfs, DNS queries, TLS handshakes and reads one log file. It never
restarts, deletes, pauses or changes anything.

Dedup: one JSON state file. One message on transition to bad (after `debounce`
consecutive bad runs), a repeat while bad every renotify_h, one RESOLVED on
recovery, immediate send on warn -> crit. Quiet hours hold priority < 5 and send
them as one digest after quiet hours. If ntfy cannot be reached, the pre-run
state is kept (the alert retries next run) and the heartbeat pings /fail.

Privacy: messages carry check names, percentages and counts only, never IP
addresses, tracker or torrent names, URLs or secrets. Healthchecks.io gets
empty-body pings.

Usage:
  nerv_alert.py [--config alerting.json] [--env ~/.config/nerv-alert/env]
                [--dry-run] [--ignore-quiet] [--verbose]
  --dry-run   print results and what would be sent; sends nothing, pings nothing,
              and keeps state in <state_file>.dryrun.json.
Exit: 0 all ok, 1 warn present, 2 crit present, 3 script error.
"""
import argparse
import copy
import datetime as dt
import json
import os
import random
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from zoneinfo import ZoneInfo

PRIO = {"crit": 5, "warn": 4, "info": 3}
HC_BASE = "https://hc-ping.com"


def sh(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001
        return 127, "", str(e)


def dexec_json(container, url, timeout=20):
    rc, out, _ = sh(["docker", "exec", container, "wget", "-qO-", "-T", "10", url], timeout)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def trace_ip(text):
    """IP from a Cloudflare /cdn-cgi/trace body (key=value lines), or None."""
    for line in text.splitlines():
        if line.startswith("ip="):
            return line[3:].strip()
    return None


class Result:
    def __init__(self):
        self.items = []

    def add(self, key, level, title, detail="", debounce=1, event=False):
        self.items.append({"key": key, "level": level, "title": title, "detail": detail,
                           "debounce": debounce, "event": event})


# ------------------------------------------------------------------ checks (read-only)

def check_disks(cfg, r):
    with open("/proc/mounts") as f:
        mounts = {ln.split()[1]: ln.split()[2] for ln in f}
    for fs in cfg["filesystems"]:
        p, label = fs["path"], fs["label"]
        if fs.get("fstype") and mounts.get(p) != fs["fstype"]:
            r.add(f"mount:{label}", "crit", f"{label} not mounted",
                  f"{p} expected {fs['fstype']}, found {mounts.get(p) or 'nothing'}")
            continue
        u = shutil.disk_usage(p)
        pct = round(100 * (u.total - u.free) / u.total, 1)
        lvl = "crit" if pct >= fs["crit_pct"] else "warn" if pct >= fs["warn_pct"] else "ok"
        r.add(f"disk:{label}", lvl, f"{label} {pct}% used",
              f"{u.free // 2**30} GiB free (warn {fs['warn_pct']}%, crit {fs['crit_pct']}%)")


def check_smart(cfg, r):
    for d in cfg["smart_devices"]:
        label = d["label"]
        rc, out, _ = sh(["sudo", "-n", "smartctl", "-j", "-n", "standby", "-H", "-A", d["path"]], 45)
        try:
            j = json.loads(out)
        except ValueError:
            r.add(f"smart:{label}", "warn", f"SMART unreadable on {label}", f"smartctl rc={rc}")
            continue
        # With -n standby, smartctl exits with bit 1 (value 2) set and does not
        # read the disk when it is in a low-power mode; it says so in
        # smartctl.messages ("Device is in STANDBY mode, exit(2)").
        msgs = " ".join(m.get("string", "") for m in j.get("smartctl", {}).get("messages", [])).lower()
        if rc & 2 and ("standby" in msgs or "sleep" in msgs):
            r.add(f"smart:{label}", "ok", f"{label} in standby (not woken)")
            continue
        if rc & 1 or rc & 2:  # command line error / device open failed
            r.add(f"smart:{label}", "warn", f"SMART unreadable on {label}", f"smartctl rc={rc}")
            continue
        probs = []
        passed = j.get("smart_status", {}).get("passed")
        if rc & 8 or passed is False:  # bit 3: "SMART status check returned DISK FAILING"
            probs.append(("crit", "overall health FAILED"))
        elif passed is None:  # not reported: unknown, not failed
            probs.append(("warn", "overall health not reported"))
        attrs = {a["id"]: a["raw"]["value"] for a in j.get("ata_smart_attributes", {}).get("table", [])}
        for aid, name in ((5, "reallocated"), (197, "pending"), (198, "offline-uncorrectable")):
            if attrs.get(aid, 0) > 0:
                probs.append(("warn", f"{name}={attrs[aid]}"))
        base = cfg.get("crc_baseline", {}).get(label)
        if base is not None and attrs.get(199, 0) > base:
            probs.append(("warn", f"UDMA CRC errors {attrs[199]} (baseline {base}): check the SATA cable"))
        nv = j.get("nvme_smart_health_information_log")
        if nv:
            if nv.get("critical_warning", 0):
                probs.append(("crit", f"NVMe critical_warning={nv['critical_warning']}"))
            if nv.get("media_errors", 0) > 0:
                probs.append(("warn", f"NVMe media_errors={nv['media_errors']}"))
            if nv.get("percentage_used", 0) >= cfg["nvme_wear_warn_pct"]:
                probs.append(("warn", f"NVMe wear {nv['percentage_used']}%"))
        temp = j.get("temperature", {}).get("current")
        if temp is not None and temp >= d.get("temp_warn_c", 55):
            probs.append(("warn", f"temperature {temp}C"))
        lvl = "crit" if any(p[0] == "crit" for p in probs) else "warn" if probs else "ok"
        r.add(f"smart:{label}", lvl, f"SMART {label}: " + ("; ".join(p[1] for p in probs) if probs else "ok"))


def check_containers(cfg, r, since_s):
    rc, out, _ = sh(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}"])
    if rc != 0:
        r.add("docker", "crit", "Docker not answering", "docker ps failed")
        return
    state = dict(ln.split("\t", 1) for ln in out.splitlines() if "\t" in ln)
    # Optional containers (profile-gated) are checked like expected ones, but
    # only while they exist.
    optional = [n for n in cfg.get("containers_optional", []) if n in state]
    expected = cfg["containers_expected_running"] + optional
    for name in expected:
        st = state.get(name)
        if st != "running":
            r.add(f"ctr:{name}", "crit" if name in cfg["containers_critical"] else "warn",
                  f"{name} is {st or 'missing'}", debounce=2)
            continue
        _, h, _ = sh(["docker", "inspect", "-f", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name])
        h = h.strip()
        lvl = ("crit" if name in cfg["containers_critical"] else "warn") if h == "unhealthy" else "ok"
        r.add(f"ctr:{name}", lvl, f"{name} {h or 'running'}", debounce=2)
    # Any other running container that reports unhealthy (profiles come and go).
    others = [n for n, s in state.items()
              if s == "running" and n not in expected and n not in cfg.get("containers_optional", [])]
    if others:
        _, out, _ = sh(["docker", "inspect", "-f",
                        "{{.Name}}\t{{if .State.Health}}{{.State.Health.Status}}{{end}}", *others])
        bad = sorted(ln.split("\t")[0].lstrip("/") for ln in out.splitlines() if ln.endswith("\tunhealthy"))
        r.add("ctr:other", "warn" if bad else "ok",
              ("unhealthy: " + ", ".join(bad)) if bad else "other containers ok", debounce=2)
    # Restart loops: die events per container in the window.
    win = cfg["restart_loop"]["window_min"] * 60
    _, out, _ = sh(["docker", "events", "--since", f"{win}s", "--until", "0s", "--filter", "type=container",
                    "--filter", "event=die", "--format", "{{.Actor.Attributes.name}}"], 30)
    counts = {}
    for n in out.split():
        counts[n] = counts.get(n, 0) + 1
    loops = {n: c for n, c in counts.items() if c >= cfg["restart_loop"]["min_dies"]}
    r.add("restart-loop", "crit" if loops else "ok",
          ("Restart loop: " + ", ".join(f"{n} x{c}" for n, c in sorted(loops.items()))) if loops else "no restart loops",
          f"{cfg['restart_loop']['min_dies']}+ exits within {cfg['restart_loop']['window_min']} min")
    # autoheal actions since the last run (informational event, batched).
    _, o1, o2 = sh(["docker", "logs", "autoheal", "--since", f"{since_s}s"], 20)
    healed = []
    for ln in (o1 + o2).splitlines():
        if "found to be unhealthy" in ln:
            try:
                healed.append(ln.split("Container ", 1)[1].split(" ", 1)[0].lstrip("/"))
            except IndexError:
                healed.append("?")
    if healed:
        r.add("autoheal", "info", "autoheal restarted: " + ", ".join(sorted(set(healed))),
              "see Dozzle for logs", event=True)


def check_tunnels(cfg, r):
    """Each Gluetun tunnel: Gluetun's own health check AND real HTTPS egress from
    the namespace's consumer, whose exit IP must differ from the home IP (leak)."""
    url = cfg["egress_probe_url"]
    home_ip = None
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            home_ip = trace_ip(resp.read().decode(errors="replace"))
    except Exception:  # noqa: BLE001
        pass  # host internet down shows up as egress failures + missing heartbeat
    running = set(sh(["docker", "ps", "--format", "{{.Names}}"])[1].split())
    for t in cfg["tunnels"]:
        gl, consumer, label = t["gluetun"], t["consumer"], t["label"]
        if t.get("optional") and gl not in running:
            continue  # profile not enabled
        # Same command the compose healthcheck uses (queries Gluetun's 127.0.0.1:9999).
        rc, _, _ = sh(["docker", "exec", gl, "/gluetun-entrypoint", "healthcheck"], 20)
        r.add(f"tun:{label}:gluetun", "ok" if rc == 0 else "crit",
              f"{label} tunnel health " + ("ok" if rc == 0 else "FAILING"), debounce=2)
        # Probe from the consumer: catches a stalled tunnel AND a consumer left
        # detached after its Gluetun container restarted.
        rc, out, _ = sh(["docker", "exec", consumer, "wget", "-qO-", "-T", "15", url], 25)
        ip = trace_ip(out) if rc == 0 else None
        if ip is None:
            r.add(f"tun:{label}:egress", "crit", f"{label} egress STALLED ({consumer} has no internet via tunnel)",
                  "restart order: Gluetun container, wait healthy, then its consumer", debounce=2)
        elif home_ip and ip == home_ip:
            r.add(f"tun:{label}:egress", "crit", f"{label} LEAK: {consumer} exits with the home IP")
        else:
            r.add(f"tun:{label}:egress", "ok", f"{label} egress ok via VPN")
    ti = dexec_json("qbittorrent", "http://127.0.0.1:8080/api/v2/transfer/info")
    if ti is None:
        r.add("qbt:conn", "warn", "qBittorrent API not answering", debounce=2)
    else:
        cs = ti.get("connection_status")
        lvl = {"connected": "ok", "firewalled": "warn"}.get(cs, "crit")
        r.add("qbt:conn", lvl, f"qBittorrent connection_status={cs}",
              "firewalled = forwarded port not reachable" if cs == "firewalled" else "", debounce=2)


def check_pt(cfg, r, st):
    pt = cfg["pt"]
    tor = dexec_json("qbittorrent", f"http://127.0.0.1:8080/api/v2/torrents/info?category={pt['category']}")
    if tor is None:
        r.add("pt", "warn", "PT check skipped: qBittorrent API not answering", debounce=2)
        return
    now = int(dt.datetime.now().timestamp())
    seen = st.setdefault("_pt_stalled_since", {})
    cur = {t["hash"] for t in tor if t.get("state") == "stalledDL"}
    for h in list(seen):
        if h not in cur:
            del seen[h]
    for h in cur:
        seen.setdefault(h, now)
    long_stalled = [h for h in cur if now - seen[h] >= pt["stalled_dl_hours"] * 3600]
    r.add("pt:stalled", "warn" if long_stalled else "ok",
          f"PT: {len(long_stalled)} download(s) stalled > {pt['stalled_dl_hours']} h" if long_stalled
          else "PT: no long-stalled downloads")
    # H&R guard: torrents that still owe seed time AND ratio but are not seeding.
    min_seed = pt["min_seed_hours"] * 3600
    bad_states = {"error", "missingFiles", "stoppedUP", "pausedUP", "stoppedDL", "pausedDL", "unknown"}
    owing = [t for t in tor if t.get("seeding_time", 0) < min_seed and t.get("ratio", 0) < pt["min_ratio"]
             and t.get("state") in bad_states]
    r.add("pt:hnr", "crit" if owing else "ok",
          f"PT H&R risk: {len(owing)} torrent(s) not seeding before the minimum" if owing
          else "PT: all owing torrents seeding",
          ("states: " + ", ".join(sorted({t['state'] for t in owing}))) if owing else "", debounce=2)
    idle = {"stoppedUP", "pausedUP", "stoppedDL", "pausedDL", "checkingUP", "checkingDL", "metaDL"}
    no_tracker = [t for t in tor if not t.get("tracker") and t.get("state") not in idle]
    r.add("pt:tracker", "warn" if no_tracker else "ok",
          f"PT: {len(no_tracker)} torrent(s) with no working tracker" if no_tracker else "PT: trackers ok",
          "possible key problem: check tracker status in qBittorrent (do not delete torrents)" if no_tracker else "",
          debounce=3)


def _tls_get(ip, host, path, timeout=10):
    """HTTPS GET to `ip` with SNI/Host=`host`; returns (status, cert_not_after_epoch)."""
    ctx = ssl.create_default_context()
    with socket.create_connection((ip, 443), timeout=timeout) as s:
        with ctx.wrap_socket(s, server_hostname=host) as t:
            exp = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
            t.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: nerv-alert\r\n"
                      f"Connection: close\r\n\r\n".encode())
            line = t.recv(64).split(b"\r\n", 1)[0].decode(errors="replace")
            return int(line.split()[1]), exp


def _dns_a(name, server, timeout=3):
    """Minimal A-record query (stdlib only). Returns a list of IPv4 strings."""
    tid = random.randint(0, 65535)
    q = (struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
         + b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack(">HH", 1, 1))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.sendto(q, (server, 53))
        d, _ = s.recvfrom(1024)
    if struct.unpack(">H", d[0:2])[0] != tid:
        raise ValueError("DNS id mismatch")
    if d[3] & 0x0F:
        raise ValueError(f"DNS rcode {d[3] & 0x0F}")
    an = struct.unpack(">H", d[6:8])[0]
    i = 12
    while d[i]:
        i += d[i] + 1
    i += 5
    ips = []
    for _ in range(an):
        if d[i] & 0xC0 == 0xC0:
            i += 2
        else:
            while d[i]:
                i += d[i] + 1
            i += 1
        typ, _, _, rdlen = struct.unpack(">HHIH", d[i:i + 10])
        i += 10
        if typ == 1 and rdlen == 4:
            ips.append(socket.inet_ntoa(d[i:i + 4]))
        i += rdlen
    return ips


def _atfield_ip():
    rc, out, _ = sh(["tailscale", "ip", "-4"], 10)
    ip = out.strip().splitlines()[0] if rc == 0 and out.strip() else None
    return ip


def check_dns_ingress(cfg, r):
    ing = cfg["ingress"]
    at = _atfield_ip()
    if not at:
        r.add("atfield", "crit", "AT-Field (tailscale) has no IPv4 on nerv", debounce=2)
        return
    r.add("atfield", "ok", "AT-Field IPv4 present")
    host = ing["dns_probe_host"]
    # "atfield" = query AdGuard on the AT-Field IPv4, the address tailnet devices use.
    adguard = at if ing["adguard_server"] == "atfield" else ing["adguard_server"]
    # 1) AdGuard answers general queries: every tailnet device uses it for
    #    everything except geo-front.net, so AdGuard down = tailnet DNS down.
    try:
        ok = bool(_dns_a(ing["adguard_probe_name"], adguard))
        r.add("dns:adguard", "ok" if ok else "crit",
              "AdGuard resolves" if ok else "AdGuard returned no answer (tailnet DNS broken)", debounce=2)
    except Exception as e:  # noqa: BLE001
        r.add("dns:adguard", "crit", "AdGuard DNS not answering (tailnet devices lose DNS)",
              type(e).__name__, debounce=2)
    # 2) Public DNS (tailnet split DNS for geo-front.net) must point at the AT-Field IPv4.
    try:
        ans = _dns_a(host, ing["public_resolver"])
        ok = ans == [at]
        r.add("dns:public", "ok" if ok else "crit",
              "public geo-front record ok" if ok else "public geo-front record does NOT point at nerv's AT-Field IPv4",
              "" if ok else f"{len(ans)} answer(s); fix the Cloudflare wildcard record", debounce=2)
    except Exception as e:  # noqa: BLE001
        r.add("dns:public", "warn", "public resolver query failed", type(e).__name__, debounce=3)
    # 3) AdGuard rewrite (fallback path; clients without split DNS).
    try:
        ans = _dns_a(host, adguard)
        ok = ans == [at]
        r.add("dns:rewrite", "ok" if ok else "warn",
              "AdGuard rewrite ok" if ok else "AdGuard *.geo-front rewrite does NOT point at the AT-Field IPv4",
              "" if ok else "fix Filters > DNS rewrites", debounce=2)
    except Exception:  # noqa: BLE001
        pass  # already reported by dns:adguard
    # 4) HTTPS through Traefik on the AT-Field IPv4 (nerv's own IP is in the admin range).
    min_days = None
    cert_failed = False
    for probe_host, path, crit in ing["https_probes"]:
        key = f"https:{probe_host.split('.')[0]}"
        short = probe_host.split(".")[0]
        try:
            status, exp = _tls_get(at, probe_host, path)
            days = int((exp - dt.datetime.now().timestamp()) // 86400)
            min_days = days if min_days is None else min(min_days, days)
            ok = status < 400  # 404 = no Traefik router (service down or labels wrong)
            r.add(key, "ok" if ok else ("crit" if crit else "warn"), f"{short} via Traefik: HTTP {status}",
                  "403 = nerv's AT-Field IP missing from ATFIELD_ADMIN_SOURCERANGE" if status == 403 else "",
                  debounce=2)
        except ssl.SSLCertVerificationError:
            cert_failed = True
            r.add(key, "crit" if crit else "warn", f"{short}: TLS certificate INVALID", debounce=2)
        except Exception as e:  # noqa: BLE001
            r.add(key, "crit" if crit else "warn", f"{short} via Traefik unreachable", type(e).__name__, debounce=2)
    if cert_failed:
        # An expired certificate fails the handshake, so it never reaches the
        # expiry branch below: report it here.
        r.add("cert", "crit", "TLS certificate failed verification (expired or wrong)", debounce=2)
    elif min_days is not None:
        c = cfg["cert"]
        lvl = "crit" if min_days < c["crit_days"] else "warn" if min_days < c["warn_days"] else "ok"
        r.add("cert", lvl, f"TLS cert expires in {min_days} days",
              "Traefik ACME renews at 30 days left; if this fires, renewal is failing")


ISO_TS = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}) (.*)$")


def check_restic(cfg, r):
    """Local restic backup freshness from its cron log (magi-local-backup.sh writes
    `<date -Is> done` on success and `<date -Is> ERROR: ...` on failure)."""
    b = cfg["restic"]
    path = os.path.expanduser(b["log"])
    try:
        with open(path, errors="replace") as f:
            lines = f.readlines()[-400:]
    except OSError:
        r.add("backup:restic", "warn", "Local restic backup: no log yet", "no run recorded")
        return
    last_done = last_err = None
    for ln in lines:
        m = ISO_TS.match(ln.strip())
        if not m:
            continue
        ts = dt.datetime.fromisoformat(m.group(1))
        if m.group(2) == "done":
            last_done = ts
        elif m.group(2).startswith("ERROR"):
            last_err = ts
    now = dt.datetime.now(dt.timezone.utc)
    if last_err and (not last_done or last_err > last_done):
        r.add("backup:restic", "crit", "Local restic backup FAILED on its last run", f"see {b['log']}")
        return
    if not last_done:
        r.add("backup:restic", "warn", "Local restic backup: no successful run in the log")
        return
    age_h = (now - last_done).total_seconds() / 3600
    lvl = "crit" if age_h >= b["crit_h"] else "warn" if age_h >= b["warn_h"] else "ok"
    r.add("backup:restic", lvl, f"Local restic backup age {age_h:.0f} h", f"warn {b['warn_h']} h, crit {b['crit_h']} h")


def check_vw_backup(cfg, r, st):
    """Vaultwarden offsite backup freshness: newest file on the rclone remote.
    The remote name/dir are read from the container's env (backup.env), so they
    are not in the repo."""
    b = cfg["vw_backup"]
    now = dt.datetime.now(dt.timezone.utc)
    cache = st.get("_vw_backup_cache")
    if cache and (now.timestamp() - cache["checked"]) < b["check_every_h"] * 3600:
        newest = cache.get("newest")
    else:
        rc, out, _ = sh(["docker", "exec", b["container"], "printenv", "RCLONE_REMOTE_NAME", "RCLONE_REMOTE_DIR"])
        parts = out.splitlines()
        if rc != 0 or len(parts) != 2:
            r.add("backup:vw", "warn", "Vaultwarden backup: container/env not readable", debounce=2)
            return
        remote = f"{parts[0].strip()}:{parts[1].strip().rstrip('/')}"
        rc, out, _ = sh(["docker", "exec", b["container"], "rclone", "lsjson", "--files-only",
                         "--max-depth", "1", remote], 60)
        try:
            files = json.loads(out)
            newest = max(f["ModTime"] for f in files) if files else None
        except (ValueError, KeyError):
            r.add("backup:vw", "warn", "Vaultwarden backup listing failed",
                  f"rclone rc={rc} (remote auth or client_id problem?)", debounce=2)
            return
        st["_vw_backup_cache"] = {"checked": now.timestamp(), "newest": newest}
    if not newest:
        r.add("backup:vw", "crit", "Vaultwarden backup: no files on the remote")
        return
    age_h = (now - dt.datetime.fromisoformat(newest.replace("Z", "+00:00"))).total_seconds() / 3600
    lvl = "crit" if age_h >= b["crit_h"] else "warn" if age_h >= b["warn_h"] else "ok"
    r.add("backup:vw", lvl, f"Vaultwarden offsite backup age {age_h:.0f} h", f"warn {b['warn_h']} h, crit {b['crit_h']} h")


# ------------------------------------------------------------------ dedup, quiet hours, delivery

def decide(cfg, res, st, now, ignore_quiet):
    out = []
    ch = st.setdefault("checks", {})
    for it in res.items:
        k, lvl = it["key"], it["level"]
        if it.get("event"):
            out.append({"prio": PRIO[lvl], "title": it["title"], "body": it["detail"], "tags": "recycle"})
            continue
        s = ch.setdefault(k, {"level": "ok", "bad_runs": 0, "alerted": None, "last_sent": 0})
        if lvl == "ok":
            if s["alerted"]:
                out.append({"prio": 3, "title": f"RESOLVED: {it['title']}", "body": f"was {s['alerted']}",
                            "tags": "white_check_mark"})
            ch[k] = {"level": "ok", "bad_runs": 0, "alerted": None, "last_sent": 0}
            continue
        s["bad_runs"] += 1
        s["level"] = lvl
        if s["bad_runs"] < it["debounce"]:
            continue
        renot = cfg["renotify_h"][lvl] * 3600
        escalated = s["alerted"] == "warn" and lvl == "crit"
        if s["alerted"] is None or escalated or now.timestamp() - s["last_sent"] >= renot:
            again = "" if s["alerted"] is None or escalated else " (still)"
            out.append({"prio": PRIO[lvl], "title": f"{lvl.upper()}{again}: {it['title']}", "body": it["detail"],
                        "tags": "rotating_light" if lvl == "crit" else "warning"})
            s["alerted"], s["last_sent"] = lvl, now.timestamp()
    q = cfg["quiet_hours"]
    local = now.astimezone(ZoneInfo(cfg["timezone"]))
    hm = local.hour * 60 + local.minute
    start, end = (int(x.split(":")[0]) * 60 + int(x.split(":")[1]) for x in (q["start"], q["end"]))
    quiet = (hm >= start or hm < end) if start > end else (start <= hm < end)
    held = st.setdefault("held", [])
    send = []
    for m in out:
        if quiet and not ignore_quiet and m["prio"] < q["bypass_min_prio"]:
            held.append(m)
        else:
            send.append(m)
    if held and (not quiet or ignore_quiet):
        send.append({"prio": 3, "title": f"nerv overnight digest ({len(held)})",
                     "body": "\n".join(f"- {m['title']}" for m in held), "tags": "sunrise"})
        st["held"] = []
    return send, quiet


def load_env(path):
    env = {}
    if path and os.path.exists(path):
        with open(path) as f:
            for ln in f:
                ln = ln.strip()
                if ln and not ln.startswith("#") and "=" in ln:
                    k, v = ln.split("=", 1)
                    env[k.strip()] = v.strip().strip('"')
    return env


def ntfy_post(env, m, click):
    headers = {"Authorization": f"Bearer {env['NTFY_TOKEN']}", "Title": m["title"],
               "Priority": str(m["prio"]), "Tags": m["tags"]}
    if click:
        headers["Click"] = click
    req = urllib.request.Request(env["NTFY_URL"], data=(m["body"] or m["title"]).encode(),
                                 method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status == 200


def hc_ping(env, slug, suffix=""):
    key = env.get("HC_PING_KEY")
    if key:
        url = f"{HC_BASE}/{key}/{slug}{suffix}"
        urllib.request.urlopen(urllib.request.Request(url, data=b"", method="POST"), timeout=15).read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "alerting.json"))
    ap.add_argument("--env", default=os.path.expanduser("~/.config/nerv-alert/env"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ignore-quiet", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    with open(a.config) as f:
        cfg = json.load(f)
    state_path = os.path.expanduser(cfg["state_file"]) + (".dryrun.json" if a.dry_run else "")
    try:
        with open(state_path) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    now = dt.datetime.now(dt.timezone.utc)
    since = int(now.timestamp() - st.get("last_run", now.timestamp() - cfg["first_run_lookback_s"]))
    # Checks run in parallel under one global deadline, so a hung Docker daemon
    # or a stalled tunnel cannot push the run past the unit timeout: anything
    # still running at the deadline is reported as timed out, and delivery and
    # the heartbeat still happen. Each check gets its own Result and a private
    # copy of the cache keys ("_..." in state); results and caches are merged
    # back only from checks that finished.
    checks = (
        ("disks", lambda r, s: check_disks(cfg, r)),
        ("smart", lambda r, s: check_smart(cfg, r)),
        ("containers", lambda r, s: check_containers(cfg, r, max(since, 60))),
        ("tunnels", lambda r, s: check_tunnels(cfg, r)),
        ("pt", lambda r, s: check_pt(cfg, r, s)),
        ("dns_ingress", lambda r, s: check_dns_ingress(cfg, r)),
        ("restic", lambda r, s: check_restic(cfg, r)),
        ("vw_backup", lambda r, s: check_vw_backup(cfg, r, s)),
    )
    checks = [c for c in checks if c[0] not in cfg.get("disabled_checks", [])]
    ex = ThreadPoolExecutor(max_workers=len(checks) or 1)
    jobs = []
    for name, fn in checks:
        sub, sst = Result(), {k: copy.deepcopy(v) for k, v in st.items() if k.startswith("_")}
        jobs.append((name, ex.submit(fn, sub, sst), sub, sst))
    wait([j[1] for j in jobs], timeout=cfg.get("run_deadline_s", 150))
    ex.shutdown(wait=False, cancel_futures=True)
    res = Result()
    for name, fut, sub, sst in jobs:
        if not fut.done():
            res.add(f"check:{name}", "warn", f"check '{name}' timed out", "hung docker/network?", debounce=2)
        elif fut.exception() is not None:  # a broken check must not kill the others
            res.add(f"check:{name}", "warn", f"check '{name}' errored", type(fut.exception()).__name__)
        else:
            res.items.extend(sub.items)
            st.update({k: v for k, v in sst.items() if k.startswith("_")})
    before = copy.deepcopy({k: st.get(k) for k in ("checks", "held", "last_run")})
    msgs, quiet = decide(cfg, res, st, now, a.ignore_quiet)
    st["last_run"] = now.timestamp()
    worst = max((PRIO.get(i["level"], 0) for i in res.items if not i.get("event")), default=0)
    if a.verbose or a.dry_run:
        print(f"# nerv-alert {'DRY-RUN ' if a.dry_run else ''}{now.isoformat()} quiet_hours={quiet} "
              f"checks={len(res.items)}")
        for i in res.items:
            extra = f"  ({i['detail']})" if i["detail"] and i["level"] != "ok" else ""
            print(f"  [{i['level']:4}] {i['key']:<22} {i['title']}{extra}")
        print(f"# {'would send' if a.dry_run else 'sending'} {len(msgs)} ntfy message(s); "
              f"held for quiet hours: {len(st.get('held', []))}")
        for m in msgs:
            print(f"  -> prio={m['prio']} tags={m['tags']} title={m['title']!r} body={m['body']!r}")
    env = load_env(a.env)
    slug = cfg["heartbeat_slug"]
    if a.dry_run:
        print(f"# heartbeat: would POST empty body to hc-ping.com/<HC_PING_KEY>/{slug}"
              + (" (key set)" if env.get("HC_PING_KEY") else " (HC_PING_KEY not set)"))
    else:
        delivered = True
        missing = [k for k in ("NTFY_URL", "NTFY_TOKEN") if not env.get(k)]
        if msgs and missing:
            delivered = False
        for m in msgs if not missing else []:
            try:
                delivered = ntfy_post(env, m, cfg.get("click_url"))
            except Exception:  # noqa: BLE001
                delivered = False
            if not delivered:
                break  # ntfy is down: do not wait out a timeout per message
        if not delivered:
            # Keep the pre-run dedup state AND last_run, so the alerts (and the
            # autoheal events in the `since` window) are retried next run.
            # Messages already delivered in this run may then repeat once.
            for k, v in before.items():
                if v is None:
                    st.pop(k, None)
                else:
                    st[k] = v
        try:
            hc_ping(env, slug, "" if delivered else "/fail")
        except Exception:  # noqa: BLE001
            pass
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    tmp = state_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, state_path)
    return 2 if worst >= 5 else 1 if worst >= 4 else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:  # noqa: BLE001
        print(f"nerv-alert error: {type(e).__name__}: {e}", file=sys.stderr)
        code = 3
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # do not wait for check threads still stuck past the deadline
