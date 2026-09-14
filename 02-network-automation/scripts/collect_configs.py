#!/usr/bin/env python3
"""Pull running-configs from every device in the inventory and archive them.

This is the boring script that saves the day. A config archive with git history
answers "what changed, when, and who did it" without anyone having to remember.

    # Offline demo — no lab required
    python3 scripts/collect_configs.py --inventory inventory/lab.yaml --offline

    # Real run
    export NET_USER=netops NET_PASS=...
    python3 scripts/collect_configs.py --inventory inventory/lab.yaml \
        --archive ../config-archive --git-commit

    # One group only, 8 devices at a time
    python3 scripts/collect_configs.py -i inventory/lab.yaml --group access --workers 8
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import difflib
import subprocess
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
    redact,
)

SHOW_RUN = {
    "cisco_ios": "show running-config",
    "cisco_xe": "show running-config",
    "cisco_nxos": "show running-config",
    "arista_eos": "show running-config",
    "juniper_junos": "show configuration | display set",
}


def collect_one(device: Device, args, creds: dict) -> dict:
    result = {"device": device.name, "ok": False, "changed": False, "error": None}
    command = SHOW_RUN.get(device.platform, "show running-config")
    try:
        with connect(device, offline=args.offline, creds=creds) as conn:
            raw = conn.send_command(command)
    except ConnectionError_ as exc:
        result["error"] = str(exc)
        return result
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"unexpected: {exc}"
        return result

    if not raw.strip():
        result["error"] = "device returned an empty config"
        return result

    body = redact(raw) if not args.no_redact else raw

    archive = Path(args.archive)
    archive.mkdir(parents=True, exist_ok=True)
    dest = archive / f"{device.name}.cfg"

    if dest.exists():
        previous = normalize(dest.read_text(encoding="utf-8"))
        current = normalize(body)
        if previous != current:
            result["changed"] = True
            result["diff"] = "\n".join(
                difflib.unified_diff(
                    previous, current,
                    fromfile=f"{device.name} (archived)",
                    tofile=f"{device.name} (live)",
                    lineterm="", n=2,
                )
            )
    else:
        result["changed"] = True
        result["diff"] = f"(new device — {len(body.splitlines())} lines archived)"

    header = (
        f"! Collected {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M UTC} "
        f"from {device.host} via collect_configs.py\n"
        f"! Secrets redacted: {not args.no_redact}\n"
    )
    dest.write_text(header + body + "\n", encoding="utf-8")
    result["ok"] = True
    result["path"] = str(dest)
    result["lines"] = len(body.splitlines())
    return result


def git_commit(archive: Path, message: str) -> bool:
    if not (archive / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=archive, check=True)
        (archive / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=archive, check=True)
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=archive, capture_output=True, text=True
    )
    if not status.stdout.strip():
        print("git: nothing to commit")
        return False
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=archive, check=True)
    print(f"git: committed to {archive}")
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-i", "--inventory", required=True)
    ap.add_argument("--archive", default="config-archive")
    ap.add_argument("--group")
    ap.add_argument("--pattern", help="glob against device name, e.g. 'plu-idf*'")
    ap.add_argument("--workers", type=int, default=5,
                    help="parallel connections; keep modest, TACACS servers have limits")
    ap.add_argument("--offline", action="store_true", help="use the mock backend")
    ap.add_argument("--no-redact", action="store_true",
                    help="archive secrets verbatim (only for an encrypted destination)")
    ap.add_argument("--git-commit", action="store_true")
    ap.add_argument("--show-diff", action="store_true")
    args = ap.parse_args(argv)

    devices = filter_devices(load_inventory(args.inventory), args.group, args.pattern)
    if not devices:
        print("error: no devices matched", file=sys.stderr)
        return 1

    creds = {} if args.offline else get_credentials()
    print(f"Collecting from {len(devices)} device(s), {args.workers} at a time")
    if args.offline:
        print("MODE: offline (mock backend)")
    print()

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(collect_one, d, args, creds): d for d in devices}
        for future in concurrent.futures.as_completed(futures):
            res = future.result()
            results.append(res)
            if res["ok"]:
                flag = "CHANGED" if res["changed"] else "no change"
                print(f"  [ OK ]  {res['device']:<20} {res['lines']:>5} lines  {flag}")
            else:
                print(f"  [FAIL]  {res['device']:<20} {res['error']}")

    if args.show_diff:
        for res in sorted(results, key=lambda r: r["device"]):
            if res.get("changed") and res.get("diff"):
                print(f"\n{'=' * 60}\n{res['device']}\n{'=' * 60}")
                print(res["diff"])

    ok = [r for r in results if r["ok"]]
    changed = [r for r in ok if r["changed"]]
    failed = [r for r in results if not r["ok"]]

    print(f"\n{len(ok)}/{len(results)} collected, {len(changed)} changed, {len(failed)} failed")

    if args.git_commit and ok:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        names = ", ".join(r["device"] for r in changed[:5])
        more = f" (+{len(changed) - 5} more)" if len(changed) > 5 else ""
        git_commit(
            Path(args.archive),
            f"Config collection {stamp}\n\nChanged: {names}{more}" if changed
            else f"Config collection {stamp} — no changes",
        )

    if failed:
        print("\nFailed devices:", file=sys.stderr)
        for res in failed:
            print(f"  {res['device']}: {res['error']}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
