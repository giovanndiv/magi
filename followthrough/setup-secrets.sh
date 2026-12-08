#!/usr/bin/env bash
# Writes ~/.config/magi-followthrough/env (mode 600) from Vaultwarden (org magi, collection services).
# Never prints a secret. Re-run after any key rotation. Fails instead of writing a half-useful file.
set -euo pipefail
umask 077
OUT="$HOME/.config/magi-followthrough/env"
mkdir -p "$(dirname "$OUT")"
trap 'rm -f "$OUT.tmp"; bw lock >/dev/null 2>&1 || true' EXIT
S=$(bw unlock --passwordfile "$HOME/.config/bw-service-pass" --raw)
bw sync --session "$S" >/dev/null
bw list items --session "$S" | python3 -I -c '
import json, sys
raw = json.load(sys.stdin)
names = [i["name"] for i in raw]
dupes = sorted({n for n in names if names.count(n) > 1} &
               {"nerv_reader task key", "Google Calendar", "CASPER push service token (nerv)",
                "Healthchecks nerv-followthrough"})
if dupes:
    sys.exit(f"duplicate Vaultwarden items, resolve first: {dupes}")
items = {i["name"]: {f["name"]: (f.get("value") or "").strip() for f in (i.get("fields") or [])} for i in raw}
def need(item, field):
    v = items.get(item, {}).get(field, "")
    if not v:
        sys.exit(f"missing Vaultwarden item/field: {item} / {field}")
    return v
lines = ["TASK_BRIDGE_URL=" + need("nerv_reader task key", "bridge_url"),
         "NERV_READER_KEY=" + need("nerv_reader task key", "key")]
ical = [("ICAL_" + f[len("ical_"):].upper(), v) for f, v in sorted(items.get("Google Calendar", {}).items())
        if f.startswith("ical_") and v]
if not ical:
    sys.exit("no ical_* fields on the Vaultwarden item \"Google Calendar\"")
lines += [k + "=" + v for k, v in ical]
if "CASPER push service token (nerv)" in items:
    lines += ["CASPER_PUSH_URL=https://casper.geo-front.net/api/push/notify",
              "CF_ACCESS_CLIENT_ID=" + need("CASPER push service token (nerv)", "client_id"),
              "CF_ACCESS_CLIENT_SECRET=" + need("CASPER push service token (nerv)", "client_secret")]
else:
    print("note: CASPER push service token not in Vaultwarden yet; live delivery fails until it is", file=sys.stderr)
hc = items.get("Healthchecks nerv-followthrough", {}).get("ping_url", "")
if hc:
    lines.append("HC_PING_URL=" + hc)
print("\n".join(lines))
' > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
chmod 600 "$OUT"
echo "wrote $OUT ($(grep -c = "$OUT") entries; values not shown)"
