# Mock device fixtures

Canned `show` output that lets every script in this project run — and the test
suite pass — with no lab powered on. `netlib.MockConnection` looks up
`<device-name>/<slugified-command>.txt`, falling back to `_default/`.

- `_default/` — a fully compliant access switch. Every device without its own
  directory replays this.
- `plu-idf2-sw02/` — deliberately non-compliant: telnet on VTY, `snmp-server
  community public`, no AAA, no syslog, no NTP, PVST instead of rapid-PVST, no
  loopguard, no root guard on the port-channel, `ip http server` enabled, and 24
  edge ports missing BPDU guard, port-security, storm control, and voice VLAN.
  It exists so `compliance_check.py` demonstrates real findings rather than a
  wall of PASS.

To capture your own fixtures from real gear:

```bash
ssh netops@10.20.10.11 'show running-config' \
  > mock_devices/plu-idf1-sw01/show_running_config.txt
```

Redact secrets first — `netlib.redact()` does this if you route the capture
through `collect_configs.py`.
