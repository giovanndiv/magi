#!/usr/bin/env python3
"""MAGI Daily Follow-Through, run on nerv by a gendo systemd user timer.

Reads open life tasks (read-only nerv_reader bridge key) and the next days of
Calendar (private iCal feeds), asks Codex (ChatGPT plan, `codex exec`, read-only
sandbox, no tools needed) for at most one useful push, and sends it to the
owner's phone through CASPER. Quiet by default; never repeats an unchanged item
(enforced in code, not only in the prompt); never writes tasks or Calendar.

All network traffic is outbound. Secrets come from a mode-600 env file and are
never logged. The log holds counts and stages only, never task or event text.

Exit codes: 0 ok (sent, quiet or suppressed), 3 failure (nothing sent for this run).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ENV = os.path.expanduser("~/.config/magi-followthrough/env")
DEFAULT_STATE = os.path.expanduser("~/.local/state/magi-followthrough/state.json")
CALENDAR_DAYS = 3
TEXT_LIMIT = 600
HTTP_TIMEOUT = 30
MODEL_TIMEOUT = 600
NETWORK_WAIT_S = 300          # boot-time catch-up runs may start before the network is up
ESCALATION_DAYS = {0, 1, 3, 7}  # due today, or overdue by exactly 1, 3 or 7 days
USER_AGENT = "magi-followthrough/1.0 (nerv)"  # Cloudflare's bot filter rejects Python-urllib (error 1010)
TITLE_MAX = 40   # lock screen shows ~40 chars of title; CASPER itself accepts up to 80
BODY_MAX = 240   # CASPER /api/push/notify rejects bodies over 240 characters
TOKENISH = re.compile(r"[A-Za-z0-9_\-+/=]{32,}")
URLISH = re.compile(r"https?://|\b[\w-]+\.(?:ics|json|env)\b", re.I)


class StageError(Exception):
    def __init__(self, stage: str, detail: str):
        super().__init__(f"{stage}: {detail}")
        self.stage = stage


# ---------------------------------------------------------------- config / io

def read_env(path: str) -> dict:
    if not os.path.exists(path):
        raise StageError("config", f"env file missing: {path}")
    if os.stat(path).st_mode & 0o077:
        raise StageError("config", "env file must be mode 600")
    env = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    for req in ("TASK_BRIDGE_URL", "NERV_READER_KEY"):
        if not env.get(req):
            raise StageError("config", f"{req} missing from env file")
    if not any(k.startswith("ICAL_") and v for k, v in env.items()):
        raise StageError("config", "no ICAL_* calendar feeds in env file")
    return env


def load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        st = {}
    st.setdefault("sent", {})
    st.setdefault("closed_offered", [])
    st.setdefault("consecutive_failures", 0)
    st.setdefault("failure_notified", False)
    st.setdefault("last_body_hash", "")
    st.setdefault("weeks", {})
    return st


def save_state(path: str, st: dict) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def log_line(state_path: str, msg: str) -> None:
    os.makedirs(os.path.dirname(state_path), mode=0o700, exist_ok=True)
    with open(os.path.join(os.path.dirname(state_path), "log.txt"), "a", encoding="utf-8") as fh:
        fh.write(f"{dt.datetime.now(TZ).isoformat(timespec='seconds')} {msg}\n")


def http_post(url: str, payload: dict, headers: dict) -> tuple[int, bytes]:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"content-type": "application/json", "user-agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def http_get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"user-agent": USER_AGENT}),
                                timeout=HTTP_TIMEOUT) as r:
        return r.read()


def wait_for_network(url: str, budget_s: int = NETWORK_WAIT_S) -> None:
    """A Persistent=true catch-up run can start before the network is up (user units
    cannot order against network-online.target). Retry a cheap request with backoff."""
    deadline, delay = time.monotonic() + budget_s, 5
    while True:
        try:
            urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"user-agent": USER_AGENT}),
                                   timeout=10)
            return
        except urllib.error.HTTPError:
            return  # any HTTP answer means the network is up
        except Exception:  # noqa: BLE001
            if time.monotonic() > deadline:
                raise StageError("network", "network not reachable") from None
            time.sleep(delay)
            delay = min(delay * 2, 60)


def hc_ping(env: dict, suffix: str = "") -> None:
    """Optional Healthchecks.io dead-man ping (HC_PING_URL in the env file). Best effort."""
    url = env.get("HC_PING_URL")
    if not url:
        return
    try:
        urllib.request.urlopen(urllib.request.Request(url + suffix, headers={"user-agent": USER_AGENT}), timeout=10)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- tasks

def clip(v):
    if isinstance(v, str) and len(v) > TEXT_LIMIT:
        return v[:TEXT_LIMIT] + "…"
    return v


def fingerprint(task: dict) -> str:
    basis = {k: task.get(k) for k in ("title", "status", "due_date", "due_note", "revision", "notes")}
    return hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fetch_tasks(url: str, key: str) -> list[dict]:
    tasks = []
    for kind in ("action", "dated"):
        code, body = http_post(url, {"operation": "list_tasks",
                                     "arguments": {"kind": kind, "status": "open", "limit": 200}},
                               {"x-magi-nerv-key": key})
        if code != 200:
            raise StageError("tasks", f"list_tasks {kind} HTTP {code}")
        d = json.loads(body)
        auth = (d.get("authority") or {}).get("structured_store_status")
        if d.get("readOnly") is not True or auth != "authoritative":
            raise StageError("tasks", f"authority not verified ({auth})")
        tasks.extend(d.get("tasks") or [])
    return tasks


def shape_tasks(raw: list[dict]) -> list[dict]:
    out = []
    for t in raw:
        tid = t.get("id")
        if not tid:
            continue
        shaped = {k: clip(t.get(k)) for k in
                  ("id", "kind", "title", "status", "area", "priority", "due_date",
                   "due_note", "notes", "updated_at") if t.get(k) not in (None, "")}
        shaped["key"] = tid
        shaped["fingerprint"] = fingerprint(t)
        out.append(shaped)
    return out


def days_overdue(task: dict, today: dt.date):
    try:
        due = dt.date.fromisoformat(str(task.get("due_date"))[:10])
    except ValueError:
        return None
    return (today - due).days


# ---------------------------------------------------------------- calendar (iCal)

def unfold(text: str) -> list[str]:
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def parse_prop(line: str) -> tuple[str, dict, str]:
    head, _, value = line.partition(":")
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        if "=" in p:
            a, b = p.split("=", 1)
            params[a.upper()] = b.strip('"')
    return parts[0].upper(), params, value


def parse_when(value: str, params: dict):
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return dt.date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", value)
    if not m:
        raise ValueError("bad date")
    naive = dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    if m.group(3) == "Z":
        return naive.replace(tzinfo=dt.timezone.utc).astimezone(TZ)
    tz = params.get("TZID")
    try:
        zone = ZoneInfo(tz) if tz else TZ
    except Exception:  # noqa: BLE001
        zone = TZ
    return naive.replace(tzinfo=zone).astimezone(TZ)


def as_dt(v) -> dt.datetime:
    if isinstance(v, dt.datetime):
        return v
    return dt.datetime(v.year, v.month, v.day, tzinfo=TZ)


def shift_months(start, months: int):
    """start + months, or None if that day does not exist in the target month (e.g. 31st, Feb 29)."""
    y, m = divmod(start.month - 1 + months, 12)
    try:
        return start.replace(year=start.year + y, month=m + 1)
    except ValueError:
        return None


WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
SUPPORTED_PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "WKST"}
BYDAY_RE = re.compile(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")


def month_weekdays(year: int, month: int, start, specs: list[tuple[int, int]]) -> list:
    """Dates in year/month matching BYDAY specs [(ordinal or 0, weekday)], keeping start's time."""
    import calendar
    days_in = calendar.monthrange(year, month)[1]
    out = set()
    for ordinal, wd in specs:
        hits = [d for d in range(1, days_in + 1) if dt.date(year, month, d).weekday() == wd]
        if ordinal == 0:
            out.update(hits)
        elif 1 <= abs(ordinal) <= len(hits):
            out.add(hits[ordinal - 1] if ordinal > 0 else hits[ordinal])
    return [start.replace(year=year, month=month, day=d) for d in sorted(out)]


def expand(ev: dict, w1: dt.datetime, stats: dict) -> list:
    """Occurrences from DTSTART up to w1. Supports DAILY, WEEKLY (+BYDAY), MONTHLY (+BYDAY with
    ordinals such as 1MO or -1FR) and YEARLY, with INTERVAL, COUNT, UNTIL. Anything else is counted
    as unsupported, yields DTSTART only, and the model is told the calendar may be incomplete."""
    start = ev["start"]
    rule = ev.get("rrule")
    if not rule:
        return [start]
    r = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq = r.get("FREQ", "")
    specs = []
    for d in filter(None, r.get("BYDAY", "").split(",")):
        m = BYDAY_RE.match(d.strip().upper())
        specs.append((int(m.group(1) or 0), WEEKDAYS[m.group(2)]) if m else None)
    unsupported = (set(r) - SUPPORTED_PARTS) or freq not in {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"} \
        or None in specs or ("BYDAY" in r and freq == "YEARLY") \
        or (freq == "WEEKLY" and any(o for o, _ in specs if o))
    if unsupported:
        stats["unsupported_rules"] = stats.get("unsupported_rules", 0) + 1
        return [start]
    interval = max(1, int(r.get("INTERVAL", "1") or 1))
    count = int(r["COUNT"]) if "COUNT" in r else None
    until = None
    if "UNTIL" in r:
        try:
            u = parse_when(r["UNTIL"], {})
            # a date-only UNTIL includes that whole day
            until = as_dt(u) + dt.timedelta(days=1) - dt.timedelta(microseconds=1) \
                if not isinstance(u, dt.datetime) else u
        except ValueError:
            until = None
    byday = sorted(WEEKDAYS[d[-2:]] for d in r.get("BYDAY", "").split(",") if d[-2:] in WEEKDAYS)

    def nth(k: int):
        if freq == "DAILY":
            return [start + dt.timedelta(days=k * interval)]
        if freq == "WEEKLY":
            week0 = start + dt.timedelta(weeks=k * interval)
            if not byday:
                return [week0]
            base = week0 - dt.timedelta(days=week0.weekday())
            return [c for c in (base + dt.timedelta(days=d) for d in byday) if as_dt(c) >= as_dt(start)]
        months = k * interval * (12 if freq == "YEARLY" else 1)
        if freq == "MONTHLY" and specs:
            y, m = divmod(start.month - 1 + months, 12)
            return [c for c in month_weekdays(start.year + y, m + 1, start, specs) if as_dt(c) >= as_dt(start)]
        c = shift_months(start, months)
        return [c] if c is not None else []  # skip months without that day, keep going

    out, n = [], 0
    for k in range(20000):
        for c in nth(k):
            if (until and as_dt(c) > until) or (count is not None and n >= count) or as_dt(c) >= w1:
                return out
            n += 1
            out.append(c)
    return out


def parse_ics(text: str, source: str, w0: dt.datetime, w1: dt.datetime, stats: dict) -> list[dict]:
    masters, overrides, cancelled, ev = [], [], [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            ev = {"exdates": set(), "source": source}
            continue
        if line == "END:VEVENT":
            if ev and "start" in ev:
                if ev.get("status") == "CANCELLED":
                    if "recurrence_id" in ev:
                        cancelled.append(ev)  # suppresses that one occurrence of its series
                else:
                    (overrides if "recurrence_id" in ev else masters).append(ev)
            ev = None
            continue
        if ev is None or ":" not in line:
            continue
        name, params, value = parse_prop(line)
        try:
            if name == "DTSTART":
                ev["start"] = parse_when(value, params)
            elif name == "DTEND":
                ev["end"] = parse_when(value, params)
            elif name == "SUMMARY":
                ev["summary"] = value.replace("\\,", ",").replace("\\n", " ")
            elif name == "LOCATION":
                ev["location"] = value.replace("\\,", ",")
            elif name == "RRULE":
                ev["rrule"] = value
            elif name == "EXDATE":
                for v in value.split(","):
                    ev["exdates"].add(as_dt(parse_when(v, params)))
            elif name == "RECURRENCE-ID":
                ev["recurrence_id"] = as_dt(parse_when(value, params))
            elif name == "UID":
                ev["uid"] = value
            elif name == "STATUS":
                ev["status"] = value.upper()
        except ValueError:
            stats["bad_dates"] = stats.get("bad_dates", 0) + 1
            continue
    moved = {}
    for o in overrides + cancelled:
        moved.setdefault(o.get("uid"), set()).add(o["recurrence_id"])
    out = []
    for e in masters + overrides:
        skip = set() if "recurrence_id" in e else (e["exdates"] | moved.get(e.get("uid"), set()))
        length = (as_dt(e["end"]) - as_dt(e["start"])) if "end" in e else dt.timedelta(0)
        for occ in expand(e, w1, stats):
            o = as_dt(occ)
            if o in skip or o >= w1 or o + length <= w0 and o < w0:
                continue
            out.append({
                "when": occ.isoformat() if isinstance(occ, dt.datetime) else occ.isoformat() + " (all day)",
                "summary": clip(e.get("summary", "(no title)")),
                "location": clip(e.get("location", "")),
                "source": e["source"],
            })
    return out


def gather_calendar(urls: dict, fixtures: str | None, now: dt.datetime, stats: dict) -> list[dict]:
    w0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    w1 = w0 + dt.timedelta(days=CALENDAR_DAYS + 1)
    events = []
    for name, url in urls.items():
        if fixtures:
            with open(url, encoding="utf-8") as fh:
                text = fh.read()
        else:
            try:
                text = http_get(url).decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                raise StageError("calendar", f"{name} fetch failed: {type(e).__name__}") from None
        events.extend(parse_ics(text, name, w0, w1, stats))
    seen, uniq = set(), []
    for e in sorted(events, key=lambda e: e["when"]):
        k = (e["when"], e["summary"].strip().lower())
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return uniq


# ---------------------------------------------------------------- model

def run_model(prompt: str, codex: str) -> dict:
    fake = os.environ.get("FOLLOWTHROUGH_FAKE_MODEL")
    if fake:
        with open(fake, encoding="utf-8") as fh:
            return json.load(fh)
    with tempfile.TemporaryDirectory(prefix="ft-") as tmp:
        out = os.path.join(tmp, "out.json")
        cmd = [codex, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
               "--ignore-rules", "--color", "never", "-C", tmp,
               "--output-schema", os.path.join(HERE, "output.schema.json"), "-o", out, "-"]
        child_env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "LANG", "CODEX_HOME", "TZ")}
        try:
            p = subprocess.run(cmd, input=prompt, text=True, capture_output=True,
                               timeout=MODEL_TIMEOUT, env=child_env, cwd=tmp)
        except subprocess.TimeoutExpired:
            raise StageError("model", "codex timed out") from None
        if p.returncode != 0 or not os.path.exists(out):
            raise StageError("model", f"codex exit {p.returncode}")
        with open(out, encoding="utf-8") as fh:
            try:
                return json.load(fh)
            except json.JSONDecodeError:
                raise StageError("model", "output was not JSON") from None


def validate(result: dict, keys: set[str], already_offered: set[str], stats: dict) -> dict:
    for f in ("send", "title", "body", "first_move", "items", "close_these"):
        if f not in result:
            raise StageError("model", f"missing field {f}")
    if not isinstance(result["send"], bool):
        raise StageError("model", "send not boolean")
    for f in ("title", "body", "first_move"):
        if not isinstance(result[f], str):
            raise StageError("model", f"{f} not a string")
    if not isinstance(result["items"], list) or not isinstance(result["close_these"], list):
        raise StageError("model", "items/close_these not lists")
    items = [i for i in result["items"] if isinstance(i, dict) and i.get("key") in keys]
    stats["dropped_keys"] = (len(result["items"]) - len(items)) + \
        sum(1 for k in result["close_these"] if k not in keys)
    result["items"] = items[:3]
    # an expired item is offered once; a quiet run offers nothing
    result["close_these"] = [k for k in result["close_these"]
                             if k in keys and k not in already_offered] if result["send"] else []
    if result["send"]:
        if not result["title"].strip() or not result["body"].strip():
            raise StageError("model", "send=true with empty text")
        t = result["title"].strip()
        result["title"] = t if len(t) <= TITLE_MAX else t[:TITLE_MAX].rsplit(" ", 1)[0].rstrip(" ,.;:")
        result["body"] = result["body"][:BODY_MAX]
    return result


def safety_check(texts: list[str], env: dict) -> None:
    """Calendar invites and task notes are untrusted text the model reads. Refuse to push
    anything that contains a secret, a URL or a long token, so injected instructions cannot
    put a credential on the lock screen."""
    # Every env value of 8+ characters counts as a secret (whole value or its first 16 characters).
    # Keep env values long and unguessable: a short or common-word value would make ordinary pushes
    # fail with stage=safety. CASPER_PUSH_URL is public and excluded.
    secrets = [v for k, v in env.items() if v and len(v) >= 8 and k not in ("CASPER_PUSH_URL",)]
    for t in texts:
        if any(s in t or s[:16] in t for s in secrets):
            raise StageError("safety", "push text contained a configured secret")
        if TOKENISH.search(t) or URLISH.search(t):
            raise StageError("safety", "push text contained a URL or token-like string")


def compose_body(body: str, first_move: str, limit: int = BODY_MAX) -> str:
    if not first_move or first_move in body:
        return body[:limit]
    full = body + "\nFirst: " + first_move
    if len(full) <= limit:
        return full
    cut = full[:limit]
    stop = max(cut.rfind(". "), cut.rfind("\n"))
    return cut[:stop + 1].rstrip() if stop > limit // 2 else cut[:cut.rfind(" ")].rstrip() + "…"


def is_repeat(result: dict, tasks_by_key: dict, st: dict, today: dt.date) -> bool:
    """Deterministic no-repeat guard (rule 4), independent of what the model decided."""
    if result["close_these"]:
        return False  # new close offers are news
    if not result["items"]:
        body_hash = hashlib.sha256(result["body"].encode()).hexdigest()[:16]
        return body_hash == st.get("last_body_hash")
    for i in result["items"]:
        t = tasks_by_key[i["key"]]
        if st["sent"].get(i["key"]) != t["fingerprint"]:
            return False  # new or changed
        if days_overdue(t, today) in ESCALATION_DAYS:
            return False  # due today or a gentle escalation step
    return True


# ---------------------------------------------------------------- delivery

def deliver(env: dict, title: str, body: str, tag: str, dry_run: bool) -> None:
    if dry_run:
        print(f"[dry-run push] {title}\n{body}")
        return
    url = env.get("CASPER_PUSH_URL")
    if not url:
        raise StageError("deliver", "CASPER_PUSH_URL not configured")
    code, _ = http_post(url, {"title": title, "body": body, "url": "/", "tag": tag},
                        {"CF-Access-Client-Id": env.get("CF_ACCESS_CLIENT_ID", ""),
                         "CF-Access-Client-Secret": env.get("CF_ACCESS_CLIENT_SECRET", "")})
    if not 200 <= code < 300:
        raise StageError("deliver", f"push HTTP {code}")


# ---------------------------------------------------------------- run

def week_key(now: dt.datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def bump(st: dict, now: dt.datetime, field: str) -> None:
    wk = st["weeks"].setdefault(week_key(now), {"runs": 0, "sent": 0, "quiet": 0, "failed": 0})
    wk["runs"] += 1
    wk[field] = wk.get(field, 0) + 1
    for k in sorted(st["weeks"])[:-8]:
        del st["weeks"][k]


def build_prompt(tasks: list[dict], events: list[dict], st: dict, now: dt.datetime,
                 stats: dict | None = None) -> str:
    with open(os.path.join(HERE, "prompt.md"), encoding="utf-8") as fh:
        base = fh.read()
    payload = {
        "now": now.isoformat(timespec="minutes"),
        "weekday": now.strftime("%A"),
        "tasks": tasks,
        "calendar_next_days": events,
        "calendar_note": ("Some recurring events use rules this job cannot expand; the calendar list "
                          "may be incomplete. Do not claim the owner is free."
                          if (stats or {}).get("unsupported_rules") else ""),
        "previously_sent": st["sent"],
        "previously_offered_close": st["closed_offered"],
    }
    return base + "\n\nINPUT:\n```json\n" + json.dumps(payload, indent=1, default=str) + "\n```\n"


def weekly_line(st: dict, env: dict, now: dt.datetime, dry: bool, state_path: str) -> None:
    """Best effort: a failure here never fails the run or causes a re-push."""
    if now.weekday() != 6 or st.get("weekly_sent") == week_key(now):
        return
    wk = st["weeks"].get(week_key(now), {})
    try:
        deliver(env, "MAGI Follow-Through this week",
                f"{wk.get('runs', 0)} runs: {wk.get('sent', 0)} sent, {wk.get('quiet', 0)} quiet, "
                f"{wk.get('suppressed', 0)} held back as repeats, {wk.get('failed', 0)} failed.",
                "magi-followthrough-weekly", dry)
        st["weekly_sent"] = week_key(now)
        save_state(state_path, st)
    except Exception as e:  # noqa: BLE001
        log_line(state_path, f"WARN weekly line not delivered ({type(e).__name__})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", default=DEFAULT_ENV)
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--dry-run", action="store_true", help="print the push instead of sending it")
    ap.add_argument("--fixtures", help="dir with tasks.json and *.ics instead of live sources (tests)")
    ap.add_argument("--now", help="ISO datetime override (tests)")
    ap.add_argument("--codex", default=os.path.expanduser("~/.local/bin/codex"))
    a = ap.parse_args(argv)

    now = dt.datetime.fromisoformat(a.now).astimezone(TZ) if a.now else dt.datetime.now(TZ)
    dry = a.dry_run or bool(a.fixtures)
    # An explicit --dry-run never changes state, so a live check before acceptance cannot make the
    # first real run suppress items as repeats. (Fixture test runs persist to their own temp state.)
    persist = not a.dry_run
    st = load_state(a.state)
    env, stats = {}, {}
    stage = "config"
    try:
        if a.fixtures:
            with open(os.path.join(a.fixtures, "tasks.json"), encoding="utf-8") as fh:
                raw = json.load(fh)
            ical = {os.path.splitext(f)[0]: os.path.join(a.fixtures, f)
                    for f in sorted(os.listdir(a.fixtures)) if f.endswith(".ics")}
        else:
            env = read_env(a.env)
            stage = "network"
            wait_for_network(env["TASK_BRIDGE_URL"])
            stage = "tasks"
            raw = fetch_tasks(env["TASK_BRIDGE_URL"], env["NERV_READER_KEY"])
            ical = {k[len("ICAL_"):].lower(): v for k, v in env.items() if k.startswith("ICAL_")}
        stage = "calendar"
        events = gather_calendar(ical, a.fixtures, now, stats)
        tasks = shape_tasks(raw)
        by_key = {t["key"]: t for t in tasks}
        stage = "model"
        result = validate(run_model(build_prompt(tasks, events, st, now, stats), a.codex),
                          set(by_key), set(st["closed_offered"]), stats)
        outcome = "quiet"
        if result["send"] and is_repeat(result, by_key, st, now.date()):
            outcome = "suppressed"
        elif result["send"]:
            stage = "safety"
            body = compose_body(result["body"], result["first_move"])
            safety_check([result["title"], body], env)
            stage = "deliver"
            deliver(env, result["title"], body, "magi-followthrough", dry)
            outcome = "sent"
            for i in result["items"]:
                st["sent"][i["key"]] = by_key[i["key"]]["fingerprint"]
            st["closed_offered"] = sorted(set(st["closed_offered"]) | set(result["close_these"]))
            st["last_body_hash"] = hashlib.sha256(result["body"].encode()).hexdigest()[:16]
        st["sent"] = {k: v for k, v in st["sent"].items() if k in by_key}
        st["closed_offered"] = [k for k in st["closed_offered"] if k in by_key]
        st["consecutive_failures"] = 0
        st["failure_notified"] = False
        bump(st, now, outcome)
        if persist:
            save_state(a.state, st)  # persist before anything optional can fail
        log_line(a.state, f"ok outcome={outcome} tasks={len(tasks)} events={len(events)} "
                          f"items={len(result['items'])} close={len(result['close_these'])} "
                          f"dropped_keys={stats.get('dropped_keys', 0)} "
                          f"unsupported_rules={stats.get('unsupported_rules', 0)} "
                          f"bad_dates={stats.get('bad_dates', 0)}")
        hc_ping(env)
        if persist:
            weekly_line(st, env, now, dry, a.state)
        return 0
    except Exception as e:  # noqa: BLE001
        failed_stage = e.stage if isinstance(e, StageError) else stage
        st["consecutive_failures"] = st.get("consecutive_failures", 0) + 1
        bump(st, now, "failed")
        log_line(a.state, f"FAIL stage={failed_stage} type={type(e).__name__} n={st['consecutive_failures']}")
        hc_ping(env, "/fail")
        if st["consecutive_failures"] >= 2 and not st.get("failure_notified"):
            try:
                deliver(env, "MAGI Follow-Through failed",
                        f"{st['consecutive_failures']} runs in a row failed, last at: {failed_stage}. "
                        "Nothing was sent or changed.", "magi-followthrough-failure", dry)
                st["failure_notified"] = True
            except Exception:  # noqa: BLE001
                log_line(a.state, "FAIL failure notice could not be delivered (will retry next run)")
        if persist:
            save_state(a.state, st)
        print(f"follow-through failed at {failed_stage}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
