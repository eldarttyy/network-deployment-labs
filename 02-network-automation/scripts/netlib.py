#!/usr/bin/env python3
"""Shared device-connection layer for the automation scripts.

Two backends behind one interface:

  NetmikoConnection — real SSH to real gear (requires `pip install netmiko`)
  MockConnection    — replays canned output from mock_devices/

The mock backend is not a toy. It is what makes this repo demonstrable and
testable without a lab powered on, and it is how the unit tests run in CI. Every
script here takes `--offline` and works identically against either backend.

Credentials come from the environment, never from the inventory file:
    NET_USER, NET_PASS, NET_ENABLE
or from SSH keys via NET_KEYFILE.
"""

from __future__ import annotations

import fnmatch
import getpass
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("error: PyYAML is required (pip install pyyaml)", file=sys.stderr)
    raise

REPO_ROOT = Path(__file__).resolve().parent.parent
MOCK_DIR = REPO_ROOT / "mock_devices"


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------

@dataclass
class Device:
    name: str
    host: str
    platform: str = "cisco_ios"
    port: int = 22
    groups: list[str] = field(default_factory=list)
    vars: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return f"{self.name} ({self.host})"


def load_inventory(path: str | Path) -> list[Device]:
    """Load a YAML inventory into Device objects.

    Group vars are merged under host vars, host wins. Same precedence Ansible
    uses, so there is one mental model across both halves of this project.
    """
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    group_defs = data.get("groups", {}) or {}
    devices: list[Device] = []

    for name, spec in (data.get("devices") or {}).items():
        spec = spec or {}
        groups = spec.get("groups", []) or []

        merged: dict = {}
        for group in groups:
            merged.update((group_defs.get(group) or {}).get("vars", {}) or {})
        merged.update(spec.get("vars", {}) or {})

        devices.append(
            Device(
                name=name,
                host=spec.get("host", name),
                platform=spec.get("platform", merged.get("platform", "cisco_ios")),
                port=int(spec.get("port", 22)),
                groups=groups,
                vars=merged,
            )
        )
    return devices


def filter_devices(
    devices: list[Device], group: str | None = None, pattern: str | None = None
) -> list[Device]:
    out = devices
    if group:
        out = [d for d in out if group in d.groups]
    if pattern:
        out = [d for d in out if fnmatch.fnmatch(d.name, pattern)]
    return out


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------

def get_credentials(interactive: bool = True) -> dict:
    creds = {
        "username": os.environ.get("NET_USER", ""),
        "password": os.environ.get("NET_PASS", ""),
        "secret": os.environ.get("NET_ENABLE", ""),
        "key_file": os.environ.get("NET_KEYFILE", ""),
    }
    if not creds["username"] and interactive and sys.stdin.isatty():
        creds["username"] = input("Username: ")
    if not creds["password"] and not creds["key_file"] and interactive and sys.stdin.isatty():
        creds["password"] = getpass.getpass("Password: ")
    if not creds["secret"]:
        creds["secret"] = creds["password"]
    return creds


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------

class ConnectionError_(Exception):
    """Raised for any failure to reach or authenticate to a device."""


class BaseConnection:
    def __init__(self, device: Device):
        self.device = device

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def open(self) -> None: ...
    def close(self) -> None: ...
    def send_command(self, command: str) -> str: raise NotImplementedError
    def send_config(self, lines: list[str]) -> str: raise NotImplementedError
    def save(self) -> str: raise NotImplementedError


class MockConnection(BaseConnection):
    """Replays output from mock_devices/<device>/<slugified-command>.txt

    Falls back to mock_devices/_default/ so one set of canned files can serve a
    whole lab. Config pushes are recorded in memory and returned by
    `applied_config`, which is what the unit tests assert against.
    """

    def __init__(self, device: Device, mock_dir: Path = MOCK_DIR):
        super().__init__(device)
        self.mock_dir = Path(mock_dir)
        self.applied_config: list[str] = []
        self.saved = False

    @staticmethod
    def slug(command: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", command.strip().lower()).strip("_")

    def send_command(self, command: str) -> str:
        fname = f"{self.slug(command)}.txt"
        for base in (self.mock_dir / self.device.name, self.mock_dir / "_default"):
            candidate = base / fname
            if candidate.exists():
                return candidate.read_text(encoding="utf-8")
        raise ConnectionError_(
            f"no mock output for {self.device.name!r} command {command!r} "
            f"(expected {self.mock_dir}/{self.device.name}/{fname})"
        )

    def send_config(self, lines: list[str]) -> str:
        self.applied_config.extend(lines)
        return "\n".join(f"{self.device.name}(config)# {ln}" for ln in lines)

    def save(self) -> str:
        self.saved = True
        return "Building configuration...\n[OK]"


class NetmikoConnection(BaseConnection):
    """Real SSH via Netmiko."""

    def __init__(self, device: Device, creds: dict, timeout: int = 30):
        super().__init__(device)
        self.creds = creds
        self.timeout = timeout
        self.conn = None

    def open(self) -> None:
        try:
            from netmiko import ConnectHandler
            from netmiko.exceptions import (
                NetmikoAuthenticationException,
                NetmikoTimeoutException,
            )
        except ImportError as exc:
            raise ConnectionError_(
                "netmiko is not installed. `pip install -r requirements.txt`, "
                "or run with --offline to use the mock backend."
            ) from exc

        params = {
            "device_type": self.device.platform,
            "host": self.device.host,
            "port": self.device.port,
            "username": self.creds["username"],
            "password": self.creds["password"],
            "secret": self.creds["secret"],
            "conn_timeout": self.timeout,
            "fast_cli": False,   # deterministic > fast when you are changing configs
        }
        if self.creds.get("key_file"):
            params["use_keys"] = True
            params["key_file"] = self.creds["key_file"]

        try:
            self.conn = ConnectHandler(**params)
            if self.creds["secret"]:
                self.conn.enable()
        except NetmikoAuthenticationException as exc:
            raise ConnectionError_(f"{self.device}: authentication failed") from exc
        except NetmikoTimeoutException as exc:
            raise ConnectionError_(f"{self.device}: connection timed out") from exc
        except Exception as exc:  # noqa: BLE001
            raise ConnectionError_(f"{self.device}: {exc}") from exc

    def close(self) -> None:
        if self.conn:
            try:
                self.conn.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self.conn = None

    def send_command(self, command: str) -> str:
        if not self.conn:
            raise ConnectionError_("connection is not open")
        return self.conn.send_command(command, read_timeout=self.timeout * 2)

    def send_config(self, lines: list[str]) -> str:
        if not self.conn:
            raise ConnectionError_("connection is not open")
        return self.conn.send_config_set(lines, read_timeout=self.timeout * 2)

    def save(self) -> str:
        if not self.conn:
            raise ConnectionError_("connection is not open")
        return self.conn.save_config()


def connect(device: Device, offline: bool = False, creds: dict | None = None) -> BaseConnection:
    if offline:
        return MockConnection(device)
    return NetmikoConnection(device, creds or get_credentials())


# ---------------------------------------------------------------------------
# Config normalization — shared by diffing and compliance
# ---------------------------------------------------------------------------

# Lines that change on their own between two `show run` captures and would
# otherwise show up as spurious diffs every single run.
NOISE_PATTERNS = [
    r"^Building configuration",
    r"^Current configuration\s*:",
    r"^!\s*Last configuration change",
    r"^!\s*NVRAM config last updated",
    r"^ntp clock-period",
    r"^\s*$",
]
_NOISE_RE = [re.compile(p) for p in NOISE_PATTERNS]

# Anything matching these gets redacted before a config is written to disk.
SECRET_PATTERNS = [
    (re.compile(r"(secret\s+\d?\s*)(\S+)"), r"\1<REDACTED>"),
    (re.compile(r"(password\s+\d?\s*)(\S+)"), r"\1<REDACTED>"),
    (re.compile(r"(key\s+\d?\s*)(\S+)"), r"\1<REDACTED>"),
    (re.compile(r"(snmp-server community\s+)(\S+)"), r"\1<REDACTED>"),
    (re.compile(r"(pre-shared-key\s+\S*\s*)(\S+)"), r"\1<REDACTED>"),
]


def normalize(config: str) -> list[str]:
    """Strip timestamp/counter noise so diffs show real changes only."""
    out = []
    for line in config.splitlines():
        stripped = line.rstrip()
        if any(rx.search(stripped) for rx in _NOISE_RE):
            continue
        out.append(stripped)
    return out


def redact(config: str) -> str:
    """Remove secrets before writing a config to disk or version control.

    A config archive is a credential archive if you skip this step.
    """
    lines = []
    for line in config.splitlines():
        for rx, repl in SECRET_PATTERNS:
            line = rx.sub(repl, line)
        lines.append(line)
    return "\n".join(lines)
