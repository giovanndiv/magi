# MAGI Daily Follow-Through (nerv)

Status: in review, **not deployed**. Replaces the ChatGPT scheduled task "MAGI Daily Follow-Through", which ChatGPT auto-pauses when its results go unviewed (Nov 2026). Plan: Drive `work/nerv-integration/FOLLOW-THROUGH-ON-NERV-PLAN.md`. Basis: council run RUN-20261207-2355, step 1.

## What it does

Once a day at 12:00 America/New_York, a gendo systemd user timer runs `magi_followthrough.py`:

1. **Tasks:** open `action` and `dated` tasks through the MAGI bridge with the read-only `nerv_reader` key (bridge v19; list and read life tasks only; writes refused with 403).
2. **Calendar:** private iCal feeds (`ICAL_*`), today plus 3 days, recurring events expanded, duplicates across calendars removed.
3. **Reasoning:** `codex exec` on the ChatGPT plan (OpenAI documents scheduled `codex exec` on plans), `--sandbox read-only --ephemeral`, no tools, structured output (`output.schema.json`) under the rules in `prompt.md`.
4. **Delivery:** at most one push to the owner's phone through CASPER `/api/push/notify` with a Cloudflare Access service token, or nothing. CASPER accepts titles up to 80 and bodies up to 240 characters, and at most 3 pushes per day; the job keeps titles to 60 and bodies to 240. Requests carry a `magi-followthrough/1.0` user agent, because Cloudflare's bot filter rejects Python's default one (error 1010).

All traffic is outbound; nerv exposes nothing (AT-Field unchanged). The job never writes tasks or Calendar.

## Rules (prompt.md)

- Classify each open item: **obligation** (still actionable when overdue), **expired** (window passed: offered once under "close these", never reminded), **decision** (ask the one decision).
- At most 3 items, each with a prepared next step; one first move.
- **No repeats, enforced in code:** a push whose items all have unchanged fingerprints since they were last pushed is held back (counted as "suppressed"), except on the due date or at 1, 3 and 7 days overdue. A calendar-only push with an identical body is never repeated. An expired item is offered to close once, and only on a run that actually sends.
- **Quiet by default:** nothing new means no push.
- No MAGI build/housekeeping items. Calendar items mentioned only when they change what to do today or tomorrow.

## Failure and health

- A failed run sends nothing and logs the stage. The second consecutive failure (at any stage) sends one short "failed at <stage>" push, once per failure streak; a success resets it. A quiet day is not a failure.
- State is saved right after the main push; the Sunday line is best effort and can never cause a re-push.
- Optional dead-man switch: if the env file has `HC_PING_URL` (Vaultwarden item "Healthchecks nerv-followthrough", field `ping_url`), every run pings it, and failures ping `/fail`.
- Sundays add one line: runs, sent, quiet, held back and failed this week, so silence can be trusted.
- State and log: `~/.local/state/magi-followthrough/` (mode 700/600). The log holds counts and stages, never task or event text.
- Network: the script waits up to 5 minutes for the network (user units cannot order against network-online.target, and a `Persistent=true` catch-up can run right after boot). No systemd `Restart=`: a retry could double-push.

## Safety

Calendar invites and task notes are untrusted text that the model reads. Codex runs with a scrubbed environment in an empty temp directory, with no tools needed. Before delivery, the push is refused if it contains any configured secret, a URL or a long token-like string, so injected text cannot put a credential on the lock screen.

## Calendar support

Recurring events: DAILY, WEEKLY (with BYDAY), MONTHLY (with BYDAY, including ordinals such as "first Monday" `1MO` or "last Friday" `-1FR`) and YEARLY, with INTERVAL, COUNT and UNTIL. Also handled: EXDATE, moved instances, and cancelled single instances (RECURRENCE-ID with STATUS:CANCELLED). Months without the start day (the 31st, Feb 29) are skipped, not ended. Any other rule shows its first date only, is counted as `unsupported_rules` in the log, and makes the job tell the model that the calendar may be incomplete.

## Secrets

`~/.config/magi-followthrough/env` (mode 600, enforced), written by `setup-secrets.sh` from Vaultwarden `services`:

| Env | Vaultwarden item / field |
|---|---|
| `TASK_BRIDGE_URL`, `NERV_READER_KEY` | "nerv_reader task key" / `bridge_url`, `key` (the project address stays out of this public repo) |
| `ICAL_JDIVALENT`, `ICAL_JOHNDIVALENTIN` | "Google Calendar" / `ical_*` |
| `CASPER_PUSH_URL`, `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET` | "CASPER push service token (nerv)" / `client_id`, `client_secret` |
| `HC_PING_URL` (optional) | "Healthchecks nerv-followthrough" / `ping_url` |

`setup-secrets.sh` fails rather than writing a half-useful file: no calendar fields, a missing key, or duplicate item names stop it, and it never leaves a temp file behind.

## Data exposure

Task text and the next days of Calendar go to OpenAI through Codex, the same exposure as the ChatGPT scheduled task it replaces. Nothing else is sent.

## Test

    python3 -I followthrough/tests/test_followthrough.py          # synthetic fixtures, no network, no model
    python3 -I followthrough/magi_followthrough.py --fixtures followthrough/tests/fixtures --state /tmp/ft-test/state.json   # real Codex on synthetic data, push printed not sent

## Deploy (after review and owner go)

Prerequisite: the CASPER `/api/push/notify` PR merged and its Access service token stored in Vaultwarden.

    followthrough/setup-secrets.sh
    python3 -I followthrough/magi_followthrough.py --dry-run      # live sources, push printed not sent, state never written
    install -m 644 followthrough/systemd/magi-followthrough.{service,timer} ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now magi-followthrough.timer

Acceptance: 7 consecutive noon runs that either reach the phone or are correctly quiet, no expired-item reminders, no unchanged repeats, the failure path shown once. Then pause and later delete the ChatGPT task (only one runner may deliver).

Rollback: `systemctl --user disable --now magi-followthrough.timer`. Nothing else depends on it.
