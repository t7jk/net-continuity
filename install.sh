#!/bin/bash
# Instalacja net-continuity na serwerze (uruchom: sudo ./install.sh).
# Zastepuje netfallback (wylacza go; plik /usr/local/sbin/netfallback.sh zostaje jako kopia).
set -euo pipefail
cd "$(dirname "$0")"
apt-get install -y -q arp-scan >/dev/null
install -d /usr/local/lib/net-continuity/net_continuity
install -m 644 net_continuity/*.py /usr/local/lib/net-continuity/net_continuity/
cat > /usr/local/sbin/net-continuity <<'EOF'
#!/bin/sh
cd /usr/local/lib/net-continuity && exec /usr/bin/python3 -m net_continuity "$@"
EOF
chmod 755 /usr/local/sbin/net-continuity
[ -f /etc/net-continuity.conf ] || install -m 644 net-continuity.conf /etc/net-continuity.conf
install -m 644 net-continuity.service /etc/systemd/system/
systemctl daemon-reload
if systemctl is-enabled -q netfallback.service 2>/dev/null; then
    systemctl disable --now netfallback.service
fi
systemctl enable --now net-continuity.service
echo "OK: systemctl status net-continuity; sudo net-continuity status; journalctl -u net-continuity"
