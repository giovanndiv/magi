#!/usr/bin/env python3
"""MAGI Daily Follow-Through, run on nerv by a gendo systemd user timer.

Reads open life tasks (read-only nerv_reader bridge key) and the next days of
Calendar (private iCal feeds), asks Codex (ChatGPT plan, `codex exec`, read-only
sandbox, no tools needed) for at most one useful push, and sends it to the
owner's phone through CASPER. Quiet by default; never repeats an unchanged item;
never writes tasks or Calendar.

All network traffic is outbound. Secrets come from a mode-600 env file and are
never logged. The log holds counts and stages only, never task or event text.

Exit codes: 0 ok (sent or quiet), 3 failure (nothing sent for this run).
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
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE_URL = "https://nkjdetckflbtnezteewr.supabase.co/functions/v1/magi-discovery-production-bridge"
DEFAULT_ENV = os.path.expanduser("~/.config/magi-followthrough/env")
DEFAULT_STATE = os.path.expanduser("~/.local/state/magi-followthrough/state.json")
CALENDAR_DAYS = 3
TEXT_LIMIT = 600
HTTP_TIMEOUT = 30
MODEL_TIMEOUT = 600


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
                                 headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def http_get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url), timeout=HTTP_TIMEOUT) as r:
        return r.read()


# ---------------------------------------------------------------- tasks

def clip(v):
    if isinstance(v, str) and len(v) > TEXT_LIMIT:
        return v[:TEXT_LIMIT] + "…"
    return v


def fingerprint(task: dict) -> str:
    basis = {k: task.get(k) for k in ("title", "status", "due_date", "due_note", "revision", "notes")}
    return hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fetch_tasks(key: str) -> list[dict]:
    tasks = []
    for kind in ("action", "dated"):
        code, body = http_post(BRIDGE_URL,
                               {"operation": "list_tasks",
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
    except Exception:
        zone = TZ
    return naive.replace(tzinfo=zone).astimezone(TZ)


def as_dt(v) -> dt.datetime:
    if isinstance(v, dt.datetime):
        return v
    return dt.datetime(v.year, v.month, v.day, tzinfo=TZ)


def add_months(d, n: int):
    y, m = divmod(d.month - 1 + n, 12)
    try:
        return d.replace(year=d.year + y, month=m + 1)
    except ValueError:
        return None


WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def expand(ev: dict, w0: dt.datetime, w1: dt.datetime) -> list:
    start = ev["start"]
    rule = ev.get("rrule")
    if not rule:
        return [start]
    r = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq = r.get("FREQ", "")
    interval = max(1, int(r.get("INTERVAL", "1") or 1))
    count = int(r["COUNT"]) if "COUNT" in r else None
    until = None
    if "UNTIL" in r:
        try:
            until = as_dt(parse_when(r["UNTIL"], {}))
        except ValueError:
            until = None
    byday = [WEEKDAYS[d[-2:]] for d in r.get("BYDAY", "").split(",") if d[-2:] in WEEKDAYS]
    out, n, cur, i = [], 0, start, 0
    while i < 20000:
        i += 1
        cands = [cur]
        if freq == "WEEKLY" and byday:
            base = cur - dt.timedelta(days=cur.weekday())
            cands = sorted(base + dt.timedelta(days=d) for d in byday)
            cands = [c for c in cands if as_dt(c) >= as_dt(start)]
        for c in cands:
            if until and as_dt(c) > until:
                return out
            if count is not None and n >= count:
                return out
            n += 1
            if as_dt(c) >= w1:
                return out
            out.append(c)
        if freq == "DAILY":
            cur = cur + dt.timedelta(days=interval)
        elif freq == "WEEKLY":
            cur = cur + dt.timedelta(weeks=interval)
        elif freq == "MONTHLY":
            nxt = add_months(cur, interval)
            cur = nxt if nxt else add_months(cur, interval * 2)
        elif freq == "YEARLY":
            nxt = add_months(cur, 12 * interval)
            cur = nxt if nxt else add_months(cur, 24 * interval)
        else:
            return out
        if cur is None:
            return out
    return out


def parse_ics(text: str, source: str, w0: dt.datetime, w1: dt.datetime) -> list[dict]:
    masters, overrides, ev = [], [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            ev = {"exdates": set(), "source": source}
            continue
        if line == "END:VEVENT":
            if ev and "start" in ev and ev.get("status") != "CANCELLED":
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
            continue
    moved = {}
    for o in overrides:
        moved.setdefault(o.get("uid"), set()).add(o["recurrence_id"])
    out = []
    for e in masters + overrides:
        skip = e["exdates"] | moved.get(e.get("uid"), set()) if "recurrence_id" not in e else set()
        for occ in expand(e, w0, w1):
            o = as_dt(occ)
            if o in skip:
                continue
            end = as_dt(e["end"]) if "end" in e else o
            if "end" in e and occ != e["start"]:
                end = o + (as_dt(e["end"]) - as_dt(e["start"]))
            if end <= w0 and o < w0 or o >= w1:
                continue
            out.append({
                "when": occ.isoformat() if isinstance(occ, dt.datetime) else occ.isoformat() + " (all day)",
                "summary": clip(e.get("summary", "(no title)")),
                "location": clip(e.get("location", "")),
                "source": e["source"],
            })
    return out


def gather_calendar(urls: dict, fixtures: str | None, now: dt.datetime) -> list[dict]:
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
        events.extend(parse_ics(text, name, w0, w1))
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
        try:
            p = subprocess.run(cmd, input=prompt, text=True, capture_output=True, timeout=MODEL_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise StageError("model", "codex timed out") from None
        if p.returncode != 0 or not os.path.exists(out):
            raise StageError("model", f"codex exit {p.returncode}")
        with open(out, encoding="utf-8") as fh:
            try:
                return json.load(fh)
            except json.JSONDecodeError:
                raise StageError("model", "output was not JSON") from None


def validate(result: dict, keys: set[str]) -> dict:
    for f in ("send", "title", "body", "first_move", "items", "close_these"):
        if f not in result:
            raise StageError("model", f"missing field {f}")
    if not isinstance(result["send"], bool):
        raise StageError("model", "send not boolean")
    result["items"] = [i for i in result["items"] if isinstance(i, dict) and i.get("key") in keys][:3]
    result["close_these"] = [k for k in result["close_these"] if k in keys]
    if result["send"]:
        if not result["title"].strip() or not result["body"].strip():
            raise StageError("model", "send=true with empty text")
        result["title"] = result["title"][:60]
        result["body"] = result["body"][:450]
    return result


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
    wk[field] += 1
    for k in sorted(st["weeks"])[:-8]:
        del st["weeks"][k]


def build_prompt(tasks: list[dict], events: list[dict], st: dict, now: dt.datetime) -> str:
    with open(os.path.join(HERE, "prompt.md"), encoding="utf-8") as fh:
        base = fh.read()
    payload = {
        "now": now.isoformat(timespec="minutes"),
        "weekday": now.strftime("%A"),
        "tasks": tasks,
        "calendar_next_days": events,
        "previously_sent": st["sent"],
        "previously_offered_close": st["closed_offered"],
    }
    return base + "\n\nINPUT:\n```json\n" + json.dumps(payload, indent=1, default=str) + "\n```\n"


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
    st = load_state(a.state)
    env = {}
    stage = "config"
    try:
        if a.fixtures:
            env = {"CASPER_PUSH_URL": ""}
            with open(os.path.join(a.fixtures, "tasks.json"), encoding="utf-8") as fh:
                raw = json.load(fh)
            ical = {os.path.splitext(f)[0]: os.path.join(a.fixtures, f)
                    for f in sorted(os.listdir(a.fixtures)) if f.endswith(".ics")}
        else:
            env = read_env(a.env)
            stage = "tasks"
            raw = fetch_tasks(env["NERV_READER_KEY"])
            ical = {k[len("ICAL_"):].lower(): v for k, v in env.items() if k.startswith("ICAL_")}
        stage = "calendar"
        events = gather_calendar(ical, a.fixtures, now)
        tasks = shape_tasks(raw)
        stage = "model"
        result = validate(run_model(build_prompt(tasks, events, st, now), a.codex), {t["key"] for t in tasks})
        stage = "deliver"
        if result["send"]:
            body = result["body"]
            if result["first_move"] and result["first_move"] not in body:
                body = (body + "\nFirst: " + result["first_move"])[:500]
            deliver(env, result["title"], body, "magi-followthrough", a.dry_run or bool(a.fixtures))
        fp = {t["key"]: t["fingerprint"] for t in tasks}
        if result["send"]:
            for i in result["items"]:
                st["sent"][i["key"]] = fp[i["key"]]
        st["closed_offered"] = sorted(set(st["closed_offered"]) | set(result["close_these"]))
        live = set(fp)
        st["sent"] = {k: v for k, v in st["sent"].items() if k in live}
        st["closed_offered"] = [k for k in st["closed_offered"] if k in live]
        st["consecutive_failures"] = 0
        bump(st, now, "sent" if result["send"] else "quiet")
        if now.weekday() == 6 and st.get("weekly_sent") != week_key(now):
            wk = st["weeks"][week_key(now)]
            deliver(env, "MAGI Follow-Through this week",
                    f"{wk['runs']} runs: {wk['sent']} sent, {wk['quiet']} quiet, {wk['failed']} failed.",
                    "magi-followthrough-weekly", a.dry_run or bool(a.fixtures))
            st["weekly_sent"] = week_key(now)
        save_state(a.state, st)
        log_line(a.state, f"ok tasks={len(tasks)} events={len(events)} send={result['send']} "
                          f"items={len(result['items'])} close={len(result['close_these'])}")
        return 0
    except Exception as e:  # noqa: BLE001
        failed_stage = e.stage if isinstance(e, StageError) else stage
        st["consecutive_failures"] = st.get("consecutive_failures", 0) + 1
        bump(st, now, "failed")
        log_line(a.state, f"FAIL stage={failed_stage} type={type(e).__name__} n={st['consecutive_failures']}")
        if st["consecutive_failures"] == 2 and failed_stage != "deliver":
            try:
                deliver(env, "MAGI Follow-Through failed",
                        f"Two runs in a row failed at: {failed_stage}. Nothing was sent or changed.",
                        "magi-followthrough-failure", a.dry_run or bool(a.fixtures))
            except Exception:  # noqa: BLE001
                log_line(a.state, "FAIL failure-notice could not be delivered")
        save_state(a.state, st)
        print(f"follow-through failed at {failed_stage}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
