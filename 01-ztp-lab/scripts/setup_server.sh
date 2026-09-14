#!/usr/bin/env bash
# Stand up a ZTP provisioning server on RHEL/Fedora or Debian/Ubuntu.
#
#   sudo ./setup_server.sh --interface eth1 --mode dnsmasq
#   sudo ./setup_server.sh --interface eth1 --mode isc
#
# Idempotent: safe to re-run. Backs up anything it overwrites.

set -euo pipefail

IFACE=""
MODE="dnsmasq"
SERVER_IP="192.168.100.10"
SERVER_CIDR="24"
TFTP_ROOT="/srv/tftpboot"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"

die()  { echo "ERROR: $*" >&2; exit 1; }
info() { echo "==> $*"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --interface) IFACE="$2"; shift 2 ;;
        --mode)      MODE="$2";  shift 2 ;;
        --ip)        SERVER_IP="$2"; shift 2 ;;
        -h|--help)   sed -n '2,10p' "$0"; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done

[[ $EUID -eq 0 ]] || die "must run as root"
[[ -n "$IFACE" ]]  || die "--interface is required"
ip link show "$IFACE" >/dev/null 2>&1 || die "interface $IFACE does not exist"

# ---------------------------------------------------------------------------
# Safety interlock: refuse to start a DHCP server on a link that already has one.
# ---------------------------------------------------------------------------
info "Checking $IFACE for an existing DHCP server (10s listen)..."
if command -v nmap >/dev/null 2>&1; then
    if nmap --script broadcast-dhcp-discover -e "$IFACE" 2>/dev/null | grep -q "Server Identifier"; then
        die "An existing DHCP server responded on $IFACE. Refusing to start a second one.
     Move the provisioning host to an isolated VLAN before continuing."
    fi
fi
info "No competing DHCP server detected."

# ---------------------------------------------------------------------------
# Package install
# ---------------------------------------------------------------------------
if command -v dnf >/dev/null 2>&1; then
    PKG_MGR="dnf"; FAMILY="rhel"
elif command -v apt-get >/dev/null 2>&1; then
    PKG_MGR="apt-get"; FAMILY="debian"
else
    die "unsupported distro (need dnf or apt-get)"
fi

info "Installing packages ($FAMILY)..."
if [[ "$MODE" == "dnsmasq" ]]; then
    PKGS="dnsmasq nginx tcpdump"
else
    if [[ "$FAMILY" == "rhel" ]]; then
        PKGS="dhcp-server tftp-server nginx tcpdump"
    else
        PKGS="isc-dhcp-server tftpd-hpa nginx tcpdump"
    fi
fi
# shellcheck disable=SC2086
if [[ "$FAMILY" == "debian" ]]; then
    DEBIAN_FRONTEND=noninteractive $PKG_MGR install -y $PKGS
else
    $PKG_MGR install -y $PKGS
fi

# ---------------------------------------------------------------------------
# Interface addressing
# ---------------------------------------------------------------------------
if ! ip -4 addr show dev "$IFACE" | grep -q "$SERVER_IP"; then
    info "Assigning $SERVER_IP/$SERVER_CIDR to $IFACE"
    ip addr add "$SERVER_IP/$SERVER_CIDR" dev "$IFACE"
    ip link set "$IFACE" up
else
    info "$IFACE already carries $SERVER_IP"
fi

# ---------------------------------------------------------------------------
# TFTP root + config payload
# ---------------------------------------------------------------------------
info "Populating $TFTP_ROOT"
mkdir -p "$TFTP_ROOT/configs"
install -m 0644 "$REPO_ROOT/tftpboot/ztp_bootstrap.py" "$TFTP_ROOT/ztp_bootstrap.py"
if compgen -G "$REPO_ROOT/tftpboot/configs/*.cfg" >/dev/null; then
    install -m 0644 "$REPO_ROOT"/tftpboot/configs/*.cfg "$TFTP_ROOT/configs/"
else
    echo "WARNING: no rendered .cfg files found. Run render_configs.py first." >&2
fi

# TFTP daemons run unprivileged. World-readable, and directories traversable.
chmod -R a+rX "$TFTP_ROOT"

# SELinux: the #1 silent failure on RHEL-family. Files copied into /srv get the
# wrong label and tftpd returns "file not found" with zero useful logging.
if command -v getenforce >/dev/null 2>&1 && [[ "$(getenforce)" != "Disabled" ]]; then
    info "Applying SELinux labels to $TFTP_ROOT"
    semanage fcontext -a -t tftpdir_rw_t "${TFTP_ROOT}(/.*)?" 2>/dev/null || true
    restorecon -Rv "$TFTP_ROOT" >/dev/null
    setsebool -P httpd_read_user_content 1 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# Service configuration
# ---------------------------------------------------------------------------
backup() { [[ -f "$1" ]] && cp -a "$1" "$1.bak-$STAMP" && info "backed up $1"; return 0; }

if [[ "$MODE" == "dnsmasq" ]]; then
    mkdir -p /etc/dnsmasq.d
    backup /etc/dnsmasq.d/ztp.conf
    sed -e "s/^interface=.*/interface=$IFACE/" \
        -e "s/192\.168\.100\.10/$SERVER_IP/g" \
        "$REPO_ROOT/dhcp/dnsmasq.conf" > /etc/dnsmasq.d/ztp.conf
    touch /etc/dnsmasq.d/reservations.conf
    info "Validating dnsmasq config"
    dnsmasq --test || die "dnsmasq config is invalid"
    systemctl enable --now dnsmasq
    systemctl restart dnsmasq
    SERVICES="dnsmasq"
else
    backup /etc/dhcp/dhcpd.conf
    mkdir -p /etc/dhcp
    sed -e "s/192\.168\.100\.10/$SERVER_IP/g" "$REPO_ROOT/dhcp/dhcpd.conf" > /etc/dhcp/dhcpd.conf
    touch /etc/dhcp/reservations.conf
    info "Validating dhcpd config"
    dhcpd -t -cf /etc/dhcp/dhcpd.conf || die "dhcpd config is invalid"

    if [[ "$FAMILY" == "rhel" ]]; then
        systemctl enable --now tftp.socket
    else
        sed -i "s|^TFTP_DIRECTORY=.*|TFTP_DIRECTORY=\"$TFTP_ROOT\"|" /etc/default/tftpd-hpa
        systemctl enable --now tftpd-hpa
        systemctl restart tftpd-hpa
    fi
    systemctl enable --now dhcpd 2>/dev/null || systemctl enable --now isc-dhcp-server
    SERVICES="dhcpd tftp"
fi

# ---------------------------------------------------------------------------
# HTTP for config + image delivery (faster and more debuggable than TFTP)
# ---------------------------------------------------------------------------
info "Configuring nginx to serve $TFTP_ROOT"
backup /etc/nginx/conf.d/ztp.conf
mkdir -p /etc/nginx/conf.d
cat > /etc/nginx/conf.d/ztp.conf <<NGINX
server {
    listen ${SERVER_IP}:80;
    server_name _;
    root ${TFTP_ROOT};
    autoindex on;
    access_log /var/log/nginx/ztp-access.log;

    location /configs/ { }
    location /images/  { }

    # Progress reporting endpoint from ztp_bootstrap.py. 204 = accepted, no body.
    location /ztp/status {
        access_log /var/log/nginx/ztp-status.log;
        return 204;
    }
}
NGINX
nginx -t || die "nginx config is invalid"
systemctl enable --now nginx
systemctl reload nginx

# ---------------------------------------------------------------------------
# Firewall
# ---------------------------------------------------------------------------
if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    info "Opening firewalld: dhcp/tftp/http on $IFACE"
    firewall-cmd --permanent --zone=trusted --change-interface="$IFACE" >/dev/null
    for svc in dhcp tftp http; do
        firewall-cmd --permanent --zone=trusted --add-service="$svc" >/dev/null
    done
    firewall-cmd --reload >/dev/null
elif command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
    info "Opening ufw: dhcp/tftp/http"
    ufw allow in on "$IFACE" to any port 67 proto udp
    ufw allow in on "$IFACE" to any port 69 proto udp
    ufw allow in on "$IFACE" to any port 80 proto tcp
fi

# ---------------------------------------------------------------------------
info "Done. Services: $SERVICES nginx"
echo
echo "Next:"
echo "  ./scripts/verify_ztp.sh $SERVER_IP"
echo "  sudo journalctl -fu ${MODE/isc/dhcpd}     # watch DHCP transactions"
echo "  sudo tcpdump -ni $IFACE -vv port 67 or port 68 or port 69"
