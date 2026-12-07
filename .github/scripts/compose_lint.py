#!/usr/bin/env python3
"""Lint the resolved MAGI compose model for image pinning and healthcheck conventions.

Input is the JSON from `docker compose --profile '*' config --format json`, so every
compose file and every optional profile is covered and YAML anchors, overrides and
variable interpolation are already resolved.

Rules (see CLAUDE.md "Upgrades and image pinning" and "Healthchecks"):
  image-unpinned     no tag, or a moving tag (latest, stable, release, ...) without @sha256
  image-floating     a partial version tag (e.g. 3.6, v3, 8) without @sha256
  hc-curl            healthcheck test calls curl (use wget, or the image's own command)
  hc-no-timeout      healthcheck has no timeout
  hc-no-start-period healthcheck has no start_period
  hc-missing         no compose healthcheck (warning only: the image may define its own)

Known violations live in the baseline file as {"<service>": {"<rule>": "<reason>"}}.
A baselined violation is reported as a warning; a new one fails the check. A baseline
entry that no longer matches anything is a warning, so it can be removed.

Usage: compose_lint.py <compose-config.json> <baseline.json>
Exit status: 0 clean or baselined only, 1 new violations, 2 usage/input error.
"""
import json
import os
import re
import sys

MOVING_TAGS = {
    "latest", "stable", "release", "edge", "nightly", "develop", "dev",
    "main", "master", "beta", "unstable", "testing", "rolling",
}
# linuxserver build tags (…-ls324) are unique per build, so treat them as pinned.
LSIO_BUILD = re.compile(r"-ls\d+$")
LEADING_VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)")
WARN_ONLY = {"hc-missing"}
GHA = os.environ.get("GITHUB_ACTIONS") == "true"


def split_image(ref):
    """Return (name, tag or None, digest or None) for an image reference."""
    digest = None
    if "@" in ref:
        ref, digest = ref.split("@", 1)
    tag = None
    last = ref.rsplit("/", 1)[-1]
    if ":" in last:
        ref, tag = ref.rsplit(":", 1)
    return ref, tag, digest


def image_findings(image):
    name, tag, digest = split_image(image)
    if digest and digest.startswith("sha256:"):
        return []
    if tag is None:
        return [("image-unpinned", f"{image}: no tag (implicit :latest) and no digest")]
    if tag.lower() in MOVING_TAGS:
        return [("image-unpinned", f"{image}: moving tag '{tag}' without @sha256 digest")]
    if LSIO_BUILD.search(tag):
        return []
    m = LEADING_VERSION.match(tag)
    if m and len(m.group(1).split(".")) < 3 and m.end() == len(tag):
        return [("image-floating", f"{image}: partial version tag '{tag}' moves with upstream releases")]
    return []


def healthcheck_findings(hc):
    if not hc:
        return [("hc-missing", "no compose healthcheck (fine only if the image defines one)")]
    if hc.get("disable"):
        return []
    out = []
    test = hc.get("test") or []
    test_str = " ".join(test) if isinstance(test, list) else str(test)
    if re.search(r"(^|[\s;&|/'\"])curl(\s|$)", test_str):
        out.append(("hc-curl", "healthcheck uses curl; use wget or the image's own health command"))
    if not hc.get("timeout"):
        out.append(("hc-no-timeout", "healthcheck has no timeout"))
    if not hc.get("start_period"):
        out.append(("hc-no-start-period", "healthcheck has no start_period"))
    return out


def emit(level, service, rule, msg):
    if GHA:
        print(f"::{level} title=compose-lint {rule} ({service})::{msg}")
    else:
        print(f"{level.upper():7} {service:24} {rule:19} {msg}")


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1]) as f:
        services = json.load(f).get("services", {})
    with open(argv[2]) as f:
        baseline = json.load(f)
    if not services:
        print("no services found in compose config", file=sys.stderr)
        return 2

    new, known, warned = 0, 0, 0
    seen = set()
    for svc in sorted(services):
        spec = services[svc]
        findings = []
        if spec.get("image"):
            findings += image_findings(spec["image"])
        findings += healthcheck_findings(spec.get("healthcheck"))
        for rule, msg in findings:
            if rule in WARN_ONLY:
                emit("notice" if GHA else "info", svc, rule, msg)
                warned += 1
            elif rule in baseline.get(svc, {}):
                seen.add((svc, rule))
                emit("warning", svc, rule, f"{msg} [baselined: {baseline[svc][rule]}]")
                known += 1
            else:
                emit("error", svc, rule, msg)
                new += 1

    stale = [(s, r) for s, rules in baseline.items() for r in rules if (s, r) not in seen]
    for svc, rule in stale:
        emit("warning", svc, rule, "baseline entry no longer matches; remove it from the baseline")

    print(f"\ncompose-lint: {len(services)} services, {new} new violation(s), "
          f"{known} baselined, {len(stale)} stale baseline entr(y/ies), {warned} informational")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
