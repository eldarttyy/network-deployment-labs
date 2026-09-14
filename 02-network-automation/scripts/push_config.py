#!/usr/bin/env python3
"""Push a templated config change to many devices, safely.

The safety model, in order:

  1. Dry-run is the DEFAULT. You must pass --apply to change anything.
  2. Every push renders per-device and shows you a diff against what is live.
  3. --confirm makes you type the device count before it proceeds.
  4. Post-change verification runs immediately; failing devices are reported.
  5. --rollback-on-fail restores the pre-change config for any device whose
     verification fails.

    # See exactly what would change, everywhere
    python3 scripts/push_config.py -i inventory/lab.yaml \
        --template templates/snmp.j2 --offline

    # Actually do it, one group, with rollback
    python3 scripts/push_config.py -i inventory/lab.yaml --group access \
        --template templates/snmp.j2 --apply --confirm --rollback-on-fail
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netlib import (  # noqa: E402
    ConnectionError_,
    Device,
    connect,
    filter_devices,
    get_credentials,
    load_inventory,
    normalize,
)

TOKEN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")

# Commands that are never allowed through this tool. Not a security boundary —
# it is a guardrail against a bad template plus a tired operator.
FORBIDDEN = [
    re.compile(r"^\s*write\s+erase", re.I),
    re.compile(r"^\s*erase\s+startup", re.I),
    re.compile(r"^\s*reload", re.I),
    re.compile(r"^\s*delete\s+.*vlan\.dat", re.I),
    re.compile(r"^\s*format\s+", re.I),
    re.compile(r"^\s*no\s+aaa\s+new-model", re.I),
]


def render(template: str, device: Device) -> list[str]:
    ctx = {"hostname": device.name, "host": device.host, "platform": device.platform}
    ctx.update({k: str(v) for k, v in device.vars.items()})
    ctx["generated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    missing = set()

    def sub(m):
        name = m.group(1)
        if name not in ctx:
            missing.add(name)
            return m.group(0)
        return ctx[name]

    body = TOKEN.sub(sub, template)
    if missing:
        raise ValueError(
            f"{device.name}: template needs vars not in inventory: {', '.join(sorted(missing))}"
        )

    lines = []
    for raw in body.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("!"):
            continue
        for rx in FORBIDDEN:
            if rx.match(line):
                raise ValueError(f"{device.name}: refusing forbidden command: {line!r}")
        lines.append(line)
    return lines


def diff_config(before: str, after: str, name: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            normalize(before), normalize(after),
            fromfile=f"{name} before", tofile=f"{name} after", lineterm="", n=1,
        )
    )


def verify(conn, checks: list[str], device: Device) -> tuple[bool, list[str]]:
    """Confirm each expected line is present in the post-change running-config."""
    running = conn.send_command("show running-config")
    missing = [c for c in checks if c.strip() and c.strip() not in running]
    return (not missing), missing


def push_one(device: Device, template: str, args, creds: dict) -> dict:
    res = {"device": device.name, "ok": False, "applied": False, "error": None, "diff": ""}
    try:
        lines = render(template, device)
    except ValueError as exc:
        res["error"] = str(exc)
        return res
    res["lines"] = lines

    try:
        with connect(device, offline=args.offline, creds=creds) as conn:
            before = conn.send_command("show running-config")

            if not args.apply:
                # Dry run: show which lines are not already present.
                normalized_before = "\n".join(normalize(before))
                new = [ln for ln in lines if ln.strip() not in normalized_before]
                res["ok"] = True
                res["would_add"] = new
                res["diff"] = (
                    "\n".join(f"+ {ln}" for ln in new) if new
                    else "(already compliant — no change needed)"
                )
                return res

            conn.send_config(lines)
            after = conn.send_command("show running-config")
            res["diff"] = diff_config(before, after, device.name)
            res["applied"] = True

            passed, missing = verify(conn, lines, device)
            if not passed:
                res["error"] = "post-change verification failed; missing: " + ", ".join(missing[:5])
                if args.rollback_on_fail:
                    # Negate what we just sent. Works for the additive changes
                    # this tool is designed for; a full config-replace rollback
                    # needs NAPALM (see napalm_facts.py --replace).
                    undo = [f"no {ln.strip()}" for ln in reversed(lines)
                            if not ln.strip().startswith("no ")]
                    conn.send_config(undo)
                    res["error"] += " [ROLLED BACK]"
                return res

            if args.save:
                conn.save()
                res["saved"] = True
            res["ok"] = True
            return res

    except ConnectionError_ as exc:
        res["error"] = str(exc)
        return res
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"unexpected: {exc}"
        return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-i", "--inventory", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--group")
    ap.add_argument("--pattern")
    ap.add_argument("--apply", action="store_true",
                    help="actually push (default is dry-run)")
    ap.add_argument("--confirm", action="store_true",
                    help="require typing the device count before applying")
    ap.add_argument("--save", action="store_true", default=True,
                    help="write memory after a successful push (default on)")
    ap.add_argument("--no-save", dest="save", action="store_false")
    ap.add_argument("--rollback-on-fail", action="store_true")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)

    template = Path(args.template).read_text(encoding="utf-8")
    devices = filter_devices(load_inventory(args.inventory), args.group, args.pattern)
    if not devices:
        print("error: no devices matched", file=sys.stderr)
        return 1

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"=== {mode} ===")
    print(f"Template: {args.template}")
    print(f"Devices:  {len(devices)}")
    for d in devices:
        print(f"  - {d}")
    print()

    if args.apply and args.confirm:
        answer = input(f"Type the number of devices to confirm ({len(devices)}): ").strip()
        if answer != str(len(devices)):
            print("Aborted — confirmation did not match.")
            return 1
        print()

    # Push serially when applying. Parallel config changes across a whole fleet
    # is how a bad template becomes a site-wide outage in four seconds instead
    # of giving you time to hit Ctrl-C.
    results = []
    for device in devices:
        creds = {} if args.offline else get_credentials()
        res = push_one(device, template, args, creds)
        results.append(res)

        status = "[ OK ]" if res["ok"] else "[FAIL]"
        print(f"{status}  {res['device']}")
        if res["diff"]:
            for line in res["diff"].splitlines():
                print(f"        {line}")
        if res["error"]:
            print(f"        ERROR: {res['error']}")
        print()

        if args.apply and not res["ok"] and not args.rollback_on_fail:
            print("Stopping after first failure. Fix it, then re-run for the remainder.")
            print("(Devices already pushed are listed above. Re-running is safe — "
                  "the changes are idempotent.)")
            break

    ok = sum(1 for r in results if r["ok"])
    print(f"{'=' * 50}")
    print(f"{ok}/{len(results)} succeeded")
    if not args.apply:
        need = sum(1 for r in results if r.get("would_add"))
        print(f"{need} device(s) would change. Re-run with --apply to push.")
    return 0 if ok == len(results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
