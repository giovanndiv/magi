#!/usr/bin/env bash
# hc-run.sh - run a command and report it to a Healthchecks.io check by slug.
#
# Usage: hc-run.sh <slug> <command> [args...]
#   e.g. hc-run.sh restic-local /home/gendo/bin/magi-local-backup.sh
#
# Pings https://hc-ping.com/<ping-key>/<slug>/start before the command and
# .../<slug>/<exit-status> after it (0 = success, anything else = failure), with
# the same rid so Healthchecks.io measures the duration
# (https://healthchecks.io/docs/http_api/). The command's own output and exit
# status pass through unchanged. A failed ping never fails the job.
#
# The ping key comes from HC_PING_KEY in ~/.config/nerv-alert/env (mode 600).
# It is handed to curl through a private config file, never on argv, so it does
# not show up in ps or in the crontab. With no key set, the command just runs.
set -uo pipefail

ENV_FILE="${NERV_ALERT_ENV:-$HOME/.config/nerv-alert/env}"

if [[ $# -lt 2 ]]; then
  echo "usage: $0 <slug> <command> [args...]" >&2
  exit 2
fi
slug="$1"
shift
if [[ ! "$slug" =~ ^[a-z0-9_-]+$ ]]; then
  echo "hc-run: invalid slug '$slug'" >&2
  exit 2
fi

key=""
if [[ -r "$ENV_FILE" ]]; then
  key="$(sed -n 's/^HC_PING_KEY=//p' "$ENV_FILE" | tail -n 1 | tr -d '"[:space:]')"
fi

cfg=""
cleanup() { [[ -n "$cfg" ]] && rm -f -- "$cfg"; }
trap cleanup EXIT

ping_hc() { # suffix
  [[ -n "$key" ]] || return 0
  if [[ -z "$cfg" ]]; then
    cfg="$(umask 077 && mktemp)" || return 0
  fi
  printf 'url = "https://hc-ping.com/%s/%s/%s?rid=%s"\n' "$key" "$slug" "$1" "$rid" >"$cfg"
  curl -fsS -m 10 --retry 3 -o /dev/null -K "$cfg" || echo "hc-run: ping '$1' failed (ignored)" >&2
}

rid="$(cat /proc/sys/kernel/random/uuid)"
ping_hc start
"$@"
rc=$?
ping_hc "$rc"
exit "$rc"
