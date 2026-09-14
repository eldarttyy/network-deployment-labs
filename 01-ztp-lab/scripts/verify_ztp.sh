#!/usr/bin/env bash
# Preflight check for the ZTP provisioning server.
#
#   ./verify_ztp.sh [server_ip]
#
# Run this BEFORE you power on a single switch. Every check here maps to a
# failure mode that otherwise shows up as "the switch just sits there" with no
# useful error anywhere.

set -uo pipefail

SERVER_IP="${1:-192.168.100.10}"
TFTP_ROOT="${TFTP_ROOT:-/srv/tftpboot}"
PASS=0; FAIL=0; WARN=0

ok()   { echo "  [ OK ]  $*"; PASS=$((PASS+1)); }
bad()  { echo "  [FAIL]  $*"; FAIL=$((FAIL+1)); }
warn() { echo "  [WARN]  $*"; WARN=$((WARN+1)); }
hdr()  { echo; echo "--- $1"; }

echo "ZTP preflight against $SERVER_IP"
echo "================================================"

hdr "1. Server reachability"
if ip -4 addr show | grep -q "inet $SERVER_IP/"; then
    ok "$SERVER_IP is configured on a local interface"
else
    bad "$SERVER_IP is not assigned to any local interface"
fi

hdr "2. DHCP service"
DHCP_SVC=""
for svc in dnsmasq dhcpd isc-dhcp-server; do
    if systemctl is-active --quiet "$svc" 2>/dev/null; then DHCP_SVC="$svc"; break; fi
done
if [[ -n "$DHCP_SVC" ]]; then
    ok "$DHCP_SVC is running"
else
    bad "no DHCP service is active (checked dnsmasq, dhcpd, isc-dhcp-server)"
fi

if ss -ulnp 2>/dev/null | grep -q ':67 '; then
    ok "UDP/67 is bound"
else
    bad "nothing is listening on UDP/67 — DHCP will never answer"
fi

hdr "3. TFTP service"
if ss -ulnp 2>/dev/null | grep -q ':69 '; then
    ok "UDP/69 is bound"
else
    bad "nothing is listening on UDP/69"
fi

if command -v tftp >/dev/null 2>&1; then
    TMPF="$(mktemp -d)/ztp_bootstrap.py"
    if timeout 10 tftp "$SERVER_IP" -c get ztp_bootstrap.py "$TMPF" 2>/dev/null && [[ -s "$TMPF" ]]; then
        ok "TFTP GET ztp_bootstrap.py succeeded ($(stat -c%s "$TMPF") bytes)"
    else
        bad "TFTP GET ztp_bootstrap.py failed — check tftp-root, permissions, SELinux"
    fi
    rm -rf "$(dirname "$TMPF")"
else
    warn "tftp client not installed; cannot test an actual transfer (dnf install tftp)"
fi

hdr "4. Config payload"
if [[ -d "$TFTP_ROOT/configs" ]]; then
    CFG_COUNT=$(find "$TFTP_ROOT/configs" -name '*.cfg' 2>/dev/null | wc -l)
    if [[ "$CFG_COUNT" -gt 0 ]]; then
        ok "$CFG_COUNT rendered config(s) present in $TFTP_ROOT/configs"
    else
        bad "no .cfg files in $TFTP_ROOT/configs — run render_configs.py"
    fi

    UNREADABLE=$(find "$TFTP_ROOT" -type f ! -perm -o=r 2>/dev/null | wc -l)
    if [[ "$UNREADABLE" -eq 0 ]]; then
        ok "all payload files are world-readable"
    else
        bad "$UNREADABLE file(s) are not world-readable; tftpd runs unprivileged"
    fi

    # Placeholder secrets in a config that is about to hit real hardware.
    if grep -rlq "PLACEHOLDER" "$TFTP_ROOT/configs" 2>/dev/null; then
        warn "config(s) still contain PLACEHOLDER secrets — set ZTP_TACACS_KEY etc. and re-render"
    else
        ok "no PLACEHOLDER secrets in rendered configs"
    fi
else
    bad "$TFTP_ROOT/configs does not exist"
fi

hdr "5. SELinux labelling"
if command -v getenforce >/dev/null 2>&1 && [[ "$(getenforce)" == "Enforcing" ]]; then
    if ls -Z "$TFTP_ROOT" 2>/dev/null | grep -q tftpdir; then
        ok "SELinux context on $TFTP_ROOT looks correct (tftpdir_*)"
    else
        bad "SELinux is Enforcing but $TFTP_ROOT is not labelled tftpdir_* — TFTP will 404 silently"
    fi
    if command -v ausearch >/dev/null 2>&1; then
        DENIALS=$(ausearch -m avc -ts recent 2>/dev/null | grep -c tftp || true)
        [[ "$DENIALS" -eq 0 ]] && ok "no recent SELinux AVC denials mentioning tftp" \
                               || warn "$DENIALS recent AVC denial(s) mention tftp — check 'ausearch -m avc -ts recent'"
    fi
else
    ok "SELinux not enforcing (or not present) — no labelling concerns"
fi

hdr "6. HTTP delivery"
if command -v curl >/dev/null 2>&1; then
    CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$SERVER_IP/ztp_bootstrap.py" || echo 000)
    [[ "$CODE" == "200" ]] && ok "HTTP GET /ztp_bootstrap.py -> 200" \
                           || bad "HTTP GET /ztp_bootstrap.py -> $CODE"
    CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$SERVER_IP/ztp/status?serial=TEST&state=preflight" || echo 000)
    [[ "$CODE" == "204" ]] && ok "status endpoint -> 204" \
                           || warn "status endpoint -> $CODE (progress reporting will be unavailable)"
else
    warn "curl not installed; skipping HTTP checks"
fi

hdr "7. DHCP option sanity"
for f in /etc/dnsmasq.d/ztp.conf /etc/dhcp/dhcpd.conf; do
    [[ -f "$f" ]] || continue
    grep -qE '(^dhcp-option=150|cisco-tftp-servers)' "$f" && ok "$f sets option 150 (Cisco TFTP)" \
                                                          || warn "$f does not set option 150"
    grep -qE '(^dhcp-option=66|tftp-server-name)'   "$f" && ok "$f sets option 66 (TFTP server name)" \
                                                          || warn "$f does not set option 66"
    grep -qE '(^dhcp-option=67|filename)'           "$f" && ok "$f sets option 67 (bootfile)" \
                                                          || bad  "$f does not set option 67 — devices will get an IP and stop"
done

hdr "8. Rogue DHCP check"
if command -v nmap >/dev/null 2>&1; then
    SERVERS=$(nmap --script broadcast-dhcp-discover 2>/dev/null | grep -c "Server Identifier" || true)
    if [[ "$SERVERS" -le 1 ]]; then
        ok "$SERVERS DHCP server(s) responding on this segment"
    else
        bad "$SERVERS DHCP servers responding — devices may get leases from the wrong one"
    fi
else
    warn "nmap not installed; cannot check for competing DHCP servers"
fi

echo
echo "================================================"
echo "PASS: $PASS   WARN: $WARN   FAIL: $FAIL"
if [[ "$FAIL" -gt 0 ]]; then
    echo "NOT READY — resolve the failures above before powering on hardware."
    exit 1
fi
[[ "$WARN" -gt 0 ]] && echo "Ready with warnings. Review them; they are usually the thing that bites you."
echo "Preflight passed."
exit 0
