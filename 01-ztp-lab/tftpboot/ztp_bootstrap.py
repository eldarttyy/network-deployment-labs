#!/usr/bin/env python
"""ZTP bootstrap — runs ON THE SWITCH, not on the provisioning server.

Delivered via DHCP option 67. The switch's ZTP process downloads this file over
TFTP/HTTP and executes it with the on-box Python interpreter (IOS-XE guestshell
or Arista EOS).

Flow:
    1. Work out what platform we are on.
    2. Read this device's own serial number.
    3. Fetch <SERIAL>.cfg from the provisioning server.
    4. Sanity-check the config before applying it (a truncated TFTP transfer that
       gets applied anyway is how you brick a switch remotely).
    5. Apply, save, and report status back to the server so the deployment
       tech has a live progress view.

Targets Python 2.7 AND 3.x syntax-compatible constructs, because on-box
interpreters vary by platform and release. No f-strings.
"""

import os
import re
import sys
import time

PROVISION_SERVER = "192.168.100.10"
CONFIG_URL_TMPL = "http://%s/configs/%s.cfg"
CONFIG_TFTP_TMPL = "tftp://%s/configs/%s.cfg"
STATUS_URL = "http://%s/ztp/status" % PROVISION_SERVER
LOG_PATH = "/tmp/ztp_bootstrap.log"

# A config that made it across intact must contain all of these. If any is
# missing the transfer was truncated or we got an error page instead of a file.
REQUIRED_MARKERS = ["hostname ", "interface Vlan", "line vty", "end"]
MIN_CONFIG_BYTES = 512


def log(msg):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        fh = open(LOG_PATH, "a")
        fh.write(line + "\n")
        fh.close()
    except (IOError, OSError):
        pass


# --------------------------------------------------------------------------
# Platform abstraction
# --------------------------------------------------------------------------

def detect_platform():
    """Return 'eos', 'iosxe', or 'unknown'."""
    try:
        import Ztp  # noqa: F401  -- Arista EOS ZTP module
        return "eos"
    except ImportError:
        pass
    try:
        from cli import cli  # noqa: F401  -- IOS-XE guestshell
        return "iosxe"
    except ImportError:
        pass
    if os.path.exists("/mnt/flash/EOS.swi"):
        return "eos"
    return "unknown"


def run_cli(platform, command):
    """Execute a CLI command on-box and return its output as a string."""
    if platform == "iosxe":
        from cli import cli
        return cli(command)
    if platform == "eos":
        import subprocess
        proc = subprocess.Popen(
            ["FastCli", "-p", "15", "-c", command],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        out, _ = proc.communicate()
        return out.decode("utf-8", "replace") if isinstance(out, bytes) else out
    raise RuntimeError("unsupported platform for CLI execution")


def get_serial(platform):
    """Read the chassis serial. This is the identity the whole scheme hangs on."""
    if platform == "iosxe":
        out = run_cli(platform, "show version")
        match = re.search(r"[Ss]ystem [Ss]erial [Nn]umber\s*:\s*(\S+)", out)
        if match:
            return match.group(1).strip().upper()
        match = re.search(r"Processor board ID\s+(\S+)", out)
        if match:
            return match.group(1).strip().upper()
    elif platform == "eos":
        out = run_cli(platform, "show version")
        match = re.search(r"Serial number:\s*(\S+)", out)
        if match:
            return match.group(1).strip().upper()

    # Last resort: some platforms expose it in the environment during ZTP.
    for var in ("SERIAL", "ZTP_SERIAL", "SYSTEM_SERIAL"):
        if os.environ.get(var):
            return os.environ[var].strip().upper()
    raise RuntimeError("could not determine chassis serial number")


# --------------------------------------------------------------------------
# Fetch
# --------------------------------------------------------------------------

def http_get(url, timeout=30):
    try:
        from urllib.request import urlopen  # py3
    except ImportError:
        from urllib2 import urlopen  # py2
    handle = urlopen(url, timeout=timeout)
    data = handle.read()
    handle.close()
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


def tftp_get(server, remote_path, local_path):
    """TFTP fallback for platforms without on-box HTTP client libraries."""
    import subprocess
    cmd = ["tftp", "-m", "binary", server, "-c", "get", remote_path, local_path]
    rc = subprocess.call(cmd)
    if rc != 0:
        raise RuntimeError("tftp get failed rc=%s" % rc)
    fh = open(local_path)
    body = fh.read()
    fh.close()
    return body


def fetch_config(serial):
    """Try HTTP first (better error reporting, resumable), then TFTP."""
    last_error = None
    for attempt in range(1, 6):
        try:
            url = CONFIG_URL_TMPL % (PROVISION_SERVER, serial)
            log("fetching %s (attempt %d)" % (url, attempt))
            return http_get(url)
        except Exception as exc:          # noqa: BLE001 - on-box, log everything
            last_error = exc
            log("  http failed: %s" % exc)
        try:
            log("falling back to TFTP for %s.cfg" % serial)
            return tftp_get(PROVISION_SERVER, "configs/%s.cfg" % serial,
                            "/tmp/%s.cfg" % serial)
        except Exception as exc:          # noqa: BLE001
            last_error = exc
            log("  tftp failed: %s" % exc)

        backoff = min(2 ** attempt, 30)
        log("  retrying in %ds" % backoff)
        time.sleep(backoff)

    raise RuntimeError("all fetch attempts failed; last error: %s" % last_error)


def validate_config(body, serial):
    """Refuse to apply anything that does not look like a complete config.

    This check exists because a half-transferred config that gets applied and
    saved leaves the switch reachable-by-nobody, and someone has to drive to the
    site with a console cable.
    """
    if len(body) < MIN_CONFIG_BYTES:
        raise RuntimeError(
            "config is only %d bytes (minimum %d) — transfer was truncated"
            % (len(body), MIN_CONFIG_BYTES)
        )
    missing = [m for m in REQUIRED_MARKERS if m not in body]
    if missing:
        raise RuntimeError("config missing expected sections: %s" % ", ".join(missing))
    if "<html" in body[:200].lower():
        raise RuntimeError("server returned an HTML error page, not a config")
    if serial not in body.upper():
        log("WARNING: serial %s not found in config body — check the mapping" % serial)
    log("config validated: %d bytes, all required sections present" % len(body))


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------

def apply_config(platform, body, serial):
    path = "/tmp/%s.cfg" % serial
    fh = open(path, "w")
    fh.write(body)
    fh.close()

    if platform == "iosxe":
        # copy to running-config (merge) rather than replacing, so the ZTP
        # process's own management reachability is not torn out from under us.
        run_cli(platform, "copy %s running-config" % path)
        run_cli(platform, "write memory")
    elif platform == "eos":
        run_cli(platform, "copy file:%s running-config" % path)
        run_cli(platform, "write memory")
    else:
        raise RuntimeError("cannot apply config on unknown platform")
    log("config applied and saved to startup")


def report_status(serial, state, detail=""):
    """Best-effort progress ping so the deployment tech has a live view.

    Never let a reporting failure abort a provisioning run.
    """
    try:
        from urllib.parse import urlencode  # py3
    except ImportError:
        from urllib import urlencode  # py2
    try:
        query = urlencode({"serial": serial, "state": state, "detail": detail[:200]})
        http_get(STATUS_URL + "?" + query, timeout=5)
    except Exception:                     # noqa: BLE001
        pass


def main():
    log("=" * 60)
    log("ZTP bootstrap starting")

    platform = detect_platform()
    log("platform: %s" % platform)
    if platform == "unknown":
        log("FATAL: unrecognized platform, aborting without changes")
        return 2

    try:
        serial = get_serial(platform)
    except Exception as exc:              # noqa: BLE001
        log("FATAL: %s" % exc)
        return 3
    log("serial: %s" % serial)
    report_status(serial, "started", platform)

    try:
        body = fetch_config(serial)
        validate_config(body, serial)
    except Exception as exc:              # noqa: BLE001
        log("FATAL: %s" % exc)
        report_status(serial, "fetch_failed", str(exc))
        # Leaving the device at factory default is the correct failure mode:
        # it stays consoles-able and it will retry ZTP on next boot.
        return 4

    try:
        apply_config(platform, body, serial)
    except Exception as exc:              # noqa: BLE001
        log("FATAL during apply: %s" % exc)
        report_status(serial, "apply_failed", str(exc))
        return 5

    report_status(serial, "complete")
    log("ZTP bootstrap complete for %s" % serial)
    log("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
