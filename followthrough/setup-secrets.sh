#!/usr/bin/env bash
# Writes ~/.config/magi-followthrough/env (mode 600) from Vaultwarden (org magi, collection services).
# Never prints a secret. Re-run after any key rotation.
set -euo pipefail
umask 077
OUT="$HOME/.config/magi-followthrough/env"
mkdir -p "$(dirname "$OUT")"
S=$(bw unlock --passwordfile "$HOME/.config/bw-service-pass" --raw)
trap 'bw lock >/dev/null 2>&1 || true' EXIT
bw sync --session "$S" >/dev/null
bw list items --session "$S" | python3 -I -c '
import json, sys
items = {i["name"]: {f["name"]: (f.get("value") or "").strip() for f in (i.get("fields") or [])}
         for i in json.load(sys.stdin)}
def need(item, field):
    v = items.get(item, {}).get(field, "")
    if not v:
        sys.exit(f"missing Vaultwarden item/field: {item} / {field}")
    return v
lines = ["NERV_READER_KEY=" + need("nerv_reader task key", "key")]
for f, v in sorted(items.get("Google Calendar", {}).items()):
    if f.startswith("ical_") and v:
        lines.append("ICAL_" + f[len("ical_"):].upper() + "=" + v)
tok = items.get("CASPER push service token (nerv)")
if tok:
    lines += ["CASPER_PUSH_URL=https://casper.geo-front.net/api/push/notify",
              "CF_ACCESS_CLIENT_ID=" + need("CASPER push service token (nerv)", "client_id"),
              "CF_ACCESS_CLIENT_SECRET=" + need("CASPER push service token (nerv)", "client_secret")]
else:
    print("note: CASPER push service token not in Vaultwarden yet; live delivery will fail until it is", file=sys.stderr)
print("\n".join(lines))
' > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
chmod 600 "$OUT"
echo "wrote $OUT ($(grep -c = "$OUT") entries; values not shown)"
