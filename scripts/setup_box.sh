#!/bin/sh
# Turn a plain Debian machine into a box: Wi-Fi anyone can join, the web page on it, HTTPS
# under the box's name, and a daily look for a newer certificate.
#
# NEVER RUN ON A MACHINE WITH A WI-FI RADIO. Written on 13 December 2026 and run that day
# on the AWS build machine (Debian 12) with WIFI=no: the web service, the certificate timer
# and the firewall rules came up. The access point and name service lines have never run,
# and the 80/443 forwarding was loaded but never reached from another device.
#
#   sudo COUNTRY=KE scripts/setup_box.sh          run from a checkout of this repository
#
# Settings, all optional except COUNTRY:
#   COUNTRY     two-letter country code; the radio may not transmit without it
#   WLAN        the Wi-Fi interface (default wlan0)
#   SSID        the network name people see (default "The Village Well")
#   LIBRARY     where the books, the uploads, the messages and tls/ live (default /library)
#   CERT_URL    where a sealed certificate is published, looked at daily when online
#   WIFI=no     skip the access point and name service (for a machine with no radio)
#
# What a phone then sees: an open network; every name answers with this box, so
# box.villagewellproject.org is this box and the phone's "sign in to network" page is this
# box's front page; ports 80 and 443 reach the web tool on 8080 and 8443.
set -eu

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WLAN="${WLAN:-wlan0}"
SSID="${SSID:-The Village Well}"
LIBRARY="${LIBRARY:-/library}"
ADDRESS="192.168.4.1"
NAME="box.villagewellproject.org"
WIFI="${WIFI:-yes}"
INSTALL=/opt/village-well

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 nftables ffmpeg curl openssl rsync >/dev/null
[ "$WIFI" = no ] || apt-get install -y -qq hostapd dnsmasq >/dev/null

# --- the programs, and a user with no rights to run them as
id villagewell >/dev/null 2>&1 || useradd --system --home-dir "$LIBRARY" --shell /usr/sbin/nologin villagewell
mkdir -p "$INSTALL" "$LIBRARY/tls" "$LIBRARY/uploads" "$LIBRARY/messages" /etc/village-well
rsync -a --delete "$HERE/tools" "$HERE/scripts" "$INSTALL/"
chown villagewell: "$LIBRARY/uploads" "$LIBRARY/messages"
chown -R villagewell: "$LIBRARY/tls"
chmod 700 "$LIBRARY/tls"
# Anything extra for the web tool goes here, such as --model-endpoint, --listen-command and
# --speak-command. Kept if it already exists.
[ -f /etc/village-well/web.env ] || echo 'WEB_ARGS=' > /etc/village-well/web.env

cat > /etc/systemd/system/village-well-web.service <<UNIT
[Unit]
Description=The Village Well web page
After=network.target

[Service]
User=villagewell
Environment=PYTHONPATH=$INSTALL/tools
EnvironmentFile=/etc/village-well/web.env
ExecStart=/usr/bin/python3 -m villagewell_web.cli serve --library-root $LIBRARY --bind 0.0.0.0 --address $ADDRESS --port 8080 --hub-name "$SSID" --network-name "$SSID" --domain $NAME --tls-dir $LIBRARY/tls \$WEB_ARGS
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT

# --- 80 and 443 reach the web tool, which runs without root on 8080 and 8443
cat > /etc/nftables.conf <<RULES
#!/usr/sbin/nft -f
flush ruleset
table inet village_well {
    chain prerouting {
        type nat hook prerouting priority dstnat;
        tcp dport 80 redirect to :8080
        tcp dport 443 redirect to :8443
    }
}
RULES

# --- a newer certificate, looked for daily and whenever a connection appears
cat > /etc/systemd/system/village-well-certificate.service <<UNIT
[Unit]
Description=Look for a newer HTTPS certificate for The Village Well

[Service]
Type=oneshot
Environment=OWNER=villagewell TLS_DIR=$LIBRARY/tls
EnvironmentFile=-/etc/village-well/certificate.env
ExecStart=/bin/sh -c 'if [ -n "\$CERT_URL" ]; then $INSTALL/scripts/box_install_certificate.sh "\$CERT_URL"; fi'
UNIT
cat > /etc/systemd/system/village-well-certificate.timer <<UNIT
[Unit]
Description=Daily look for a newer HTTPS certificate

[Timer]
OnBootSec=5min
OnUnitActiveSec=1d

[Install]
WantedBy=timers.target
UNIT
[ -z "${CERT_URL:-}" ] || echo "CERT_URL=$CERT_URL" > /etc/village-well/certificate.env

if [ "$WIFI" != no ]; then
    : "${COUNTRY:?set COUNTRY to the two-letter code of the country the box is in}"
    # The Wi-Fi interface gets a fixed address and is kept away from NetworkManager.
    cat > /etc/systemd/network/20-village-well.network <<NET
[Match]
Name=$WLAN

[Network]
Address=$ADDRESS/24
ConfigureWithoutCarrier=yes
NET
    if [ -d /etc/NetworkManager/conf.d ]; then
        printf '[keyfile]\nunmanaged-devices=interface-name:%s\n' "$WLAN" > /etc/NetworkManager/conf.d/village-well.conf
    fi
    cat > /etc/hostapd/hostapd.conf <<AP
interface=$WLAN
ssid=$SSID
country_code=$COUNTRY
ieee80211d=1
hw_mode=g
channel=6
ieee80211n=1
wmm_enabled=1
auth_algs=1
AP
    # Addresses for phones, and every name answered with this box. That one line is both
    # the captive portal and how $NAME reaches a machine with no internet.
    cat > /etc/dnsmasq.d/village-well.conf <<DNS
interface=$WLAN
bind-interfaces
dhcp-range=192.168.4.10,192.168.4.250,255.255.255.0,12h
dhcp-option=option:router,$ADDRESS
dhcp-option=option:dns-server,$ADDRESS
address=/#/$ADDRESS
DNS
    systemctl unmask hostapd
    systemctl enable --now systemd-networkd hostapd dnsmasq
    systemctl restart systemd-networkd hostapd dnsmasq
fi

systemctl daemon-reload
systemctl enable --now nftables village-well-web.service village-well-certificate.timer
systemctl restart nftables village-well-web.service
echo "Done. The page: http://$ADDRESS/  and, with a certificate in $LIBRARY/tls, https://$NAME/"
echo "To remove a message: /messages/keeper, with the code in $LIBRARY/messages/keeper-code.txt"
