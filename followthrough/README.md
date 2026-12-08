# MAGI Daily Follow-Through (nerv)

Status: in review, **not deployed**. Replaces the ChatGPT scheduled task "MAGI Daily Follow-Through", which ChatGPT auto-pauses when its results go unviewed (Nov 2026). Plan: Drive `work/nerv-integration/FOLLOW-THROUGH-ON-NERV-PLAN.md`. Basis: council run RUN-20261207-2355, step 1.

## What it does

Once a day at 12:00 America/New_York, a gendo systemd user timer runs `magi_followthrough.py`:

1. **Tasks:** open `action` and `dated` tasks through the MAGI bridge with the read-only `nerv_reader` key (bridge v19; list and read life tasks only; writes refused with 403).
2. **Calendar:** private iCal feeds (`ICAL_*`), today plus 3 days, recurring events expanded, duplicates across calendars removed.
3. **Reasoning:** `codex exec` on the ChatGPT plan (OpenAI documents scheduled `codex exec` on plans), `--sandbox read-only --ephemeral`, no tools, structured output (`output.schema.json`) under the rules in `prompt.md`.
4. **Delivery:** at most one push to the owner's phone through CASPER `/api/push/notify` with a Cloudflare Access service token, or nothing.

All traffic is outbound; nerv exposes nothing (AT-Field unchanged). The job never writes tasks or Calendar.

## Rules (prompt.md)

- Classify each open item: **obligation** (still actionable when overdue), **expired** (window passed: offered once under "close these", never reminded), **decision** (ask the one decision).
- At most 3 items, each with a prepared next step; one first move.
- **No repeats:** an item whose content fingerprint is unchanged since it was last pushed is skipped, except gentle escalation at 1, 3 and 7 days overdue.
- **Quiet by default:** nothing new means no push.
- No MAGI build/housekeeping items. Calendar items mentioned only when they change what to do today or tomorrow.

## Failure and health

- A failed run sends nothing and logs the stage. The second consecutive failure sends one short "failed at <stage>" push. A quiet day is not a failure.
- Sundays add one line: runs, sent, quiet, failed this week, so silence can be trusted.
- State and log: `~/.local/state/magi-followthrough/` (mode 700/600). The log holds counts and stages, never task or event text.

## Secrets

`~/.config/magi-followthrough/env` (mode 600, enforced), written by `setup-secrets.sh` from Vaultwarden `services`:

| Env | Vaultwarden item / field |
|---|---|
| `NERV_READER_KEY` | "nerv_reader task key" / `key` |
| `ICAL_JDIVALENT`, `ICAL_JOHNDIVALENTIN` | "Google Calendar" / `ical_*` |
| `CASPER_PUSH_URL`, `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET` | "CASPER push service token (nerv)" / `client_id`, `client_secret` |

## Data exposure

Task text and the next days of Calendar go to OpenAI through Codex, the same exposure as the ChatGPT scheduled task it replaces. Nothing else is sent.

## Test

    python3 -I followthrough/tests/test_followthrough.py          # synthetic fixtures, no network, no model
    python3 -I followthrough/magi_followthrough.py --fixtures followthrough/tests/fixtures --state /tmp/ft-test/state.json   # real Codex on synthetic data, push printed not sent

## Deploy (after review and owner go)

Prerequisite: the CASPER `/api/push/notify` PR merged and its Access service token stored in Vaultwarden.

    followthrough/setup-secrets.sh
    python3 -I followthrough/magi_followthrough.py --dry-run      # live sources, push printed not sent
    install -m 644 followthrough/systemd/magi-followthrough.{service,timer} ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now magi-followthrough.timer

Acceptance: 7 consecutive noon runs that either reach the phone or are correctly quiet, no expired-item reminders, no unchanged repeats, the failure path shown once. Then pause and later delete the ChatGPT task (only one runner may deliver).

Rollback: `systemctl --user disable --now magi-followthrough.timer`. Nothing else depends on it.
