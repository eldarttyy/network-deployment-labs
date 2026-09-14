#!/usr/bin/env python3
"""Generate Prometheus file_sd target files from the project 02 inventory.

There is one list of devices in this repo. It lives in
``02-network-automation/inventory/lab.yaml`` and it is what the automation, the
compliance audit, and now the monitoring all read. A monitoring system with its
own private device list is a monitoring system that will silently stop covering
the switch someone racked last Tuesday.

Usage
-----
    python3 scripts/gen_targets.py                      # write both target files
    python3 scripts/gen_targets.py --check              # exit 1 if out of date
    python3 scripts/gen_targets.py --reload             # write, then hot-reload

``--check`` is the CI form: it fails the build when someone adds a device to the
inventory without regenerating targets.

Run it from cron, or after any inventory change:

    */10 * * * * cd /opt/netmon && ./scripts/gen_targets.py --reload
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - environment problem, not logic
    sys.exit("PyYAML is required: pip install pyyaml")

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
DEFAULT_INVENTORY = PROJECT.parent / "02-network-automation" / "inventory" / "lab.yaml"
TARGET_DIR = PROJECT / "prometheus" / "targets"

# Devices in these inventory groups are polled over SNMP.
SNMP_GROUPS = {"access", "distribution", "core"}

# Extra ICMP probe destinations that are not switches — services whose
# reachability you want charted next to the network's.
STATIC_ICMP = [
    {"labels": {"site": "PLU-HQ", "kind": "service", "device": "ntp-01"},
     "targets": ["10.20.10.5"]},
    {"labels": {"site": "PLU-HQ", "kind": "service", "device": "syslog-01"},
     "targets": ["10.20.10.6"]},
    {"labels": {"site": "INTERNET", "kind": "external", "device": "public-dns"},
     "targets": ["1.1.1.1"]},
]


def load_inventory(path: Path) -> dict:
    with path.open() as fh:
        data = yaml.safe_load(fh) or {}
    if "devices" not in data:
        raise SystemExit(f"{path}: no 'devices' key — is this the right inventory?")
    return data


def merge_vars(inventory: dict, device: dict) -> dict:
    """Group vars first, device vars last. Same precedence as netlib.py."""
    merged: dict = {}
    for group in device.get("groups", []):
        merged.update((inventory.get("groups", {}).get(group) or {}).get("vars", {}) or {})
    merged.update(device.get("vars", {}) or {})
    return merged


def closet_of(name: str) -> str:
    """plu-idf2-sw02 -> IDF2. Naming convention is load-bearing; see project 04."""
    parts = name.split("-")
    return parts[1].upper() if len(parts) >= 2 else "UNKNOWN"


def build_snmp_targets(inventory: dict) -> list[dict]:
    site = (inventory.get("groups", {}).get("all", {}).get("vars", {}) or {}).get("site", "PLU-HQ")
    entries = []
    for name, device in sorted((inventory.get("devices") or {}).items()):
        groups = set(device.get("groups", []))
        if not groups & SNMP_GROUPS:
            continue
        host = device.get("host")
        if not host:
            print(f"warning: {name} has no host, skipping", file=sys.stderr)
            continue
        merged = merge_vars(inventory, device)
        entries.append({
            "labels": {
                "site": merged.get("site", site),
                "closet": closet_of(name),
                "rack": merged.get("rack", "unknown"),
                "role": merged.get("role", "unknown"),
                "device": name,
            },
            "targets": [host],
        })
    return entries


def build_icmp_targets(inventory: dict) -> list[dict]:
    """Ping the gateways and the services, not every access switch.

    Every switch is already covered by the SNMP scrape; a second probe per switch
    doubles the alert volume for one device failure without adding information.
    ICMP is here for the things SNMP cannot see.
    """
    entries = []
    for name, device in sorted((inventory.get("devices") or {}).items()):
        if "distribution" in device.get("groups", []) or "core" in device.get("groups", []):
            merged = merge_vars(inventory, device)
            entries.append({
                "labels": {
                    "site": merged.get("site", "PLU-HQ"),
                    "kind": "gateway",
                    "device": name,
                },
                "targets": [device["host"]],
            })
    return entries + STATIC_ICMP


def write_if_changed(path: Path, payload: list[dict], check_only: bool) -> bool:
    """Return True if the file on disk differs from what we would write."""
    rendered = json.dumps(payload, indent=2) + "\n"
    current = path.read_text() if path.exists() else None
    if current == rendered:
        return False
    if check_only:
        print(f"OUT OF DATE: {path}", file=sys.stderr)
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write-then-rename: Prometheus watches this directory and will happily read
    # a half-written file if you give it the chance.
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(rendered)
    tmp.replace(path)
    print(f"wrote {path} ({len(payload)} entries)")
    return True


def reload_prometheus(url: str) -> None:
    try:
        req = urllib.request.Request(f"{url}/-/reload", method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
        print(f"reloaded {url}")
    except urllib.error.URLError as exc:
        # file_sd is re-read on a timer anyway, so a failed reload delays the
        # change by refresh_interval; it does not lose it.
        print(f"warning: reload failed ({exc}); targets will be picked up "
              f"within refresh_interval anyway", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--inventory", type=Path, default=DEFAULT_INVENTORY)
    ap.add_argument("-o", "--outdir", type=Path, default=TARGET_DIR)
    ap.add_argument("--check", action="store_true",
                    help="do not write; exit 1 if the target files are stale")
    ap.add_argument("--reload", action="store_true",
                    help="POST /-/reload to Prometheus after writing")
    ap.add_argument("--prometheus-url", default="http://localhost:9090")
    args = ap.parse_args()

    if not args.inventory.exists():
        print(f"inventory not found: {args.inventory}", file=sys.stderr)
        return 2

    inventory = load_inventory(args.inventory)
    changed = False
    changed |= write_if_changed(args.outdir / "switches.json",
                                build_snmp_targets(inventory), args.check)
    changed |= write_if_changed(args.outdir / "icmp.json",
                                build_icmp_targets(inventory), args.check)

    if args.check:
        if changed:
            print("run scripts/gen_targets.py to regenerate", file=sys.stderr)
            return 1
        print("targets are up to date")
        return 0

    if not changed:
        print("no changes")
    elif args.reload:
        reload_prometheus(args.prometheus_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
