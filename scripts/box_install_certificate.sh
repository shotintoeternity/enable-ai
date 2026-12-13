#!/bin/sh
# Put a new HTTPS certificate on a box, from a stick or from the internet.
#
#   box_install_certificate.sh /media/stick/tls        a folder holding the two .pem files
#   box_install_certificate.sh /media/stick/box-cert.enc   the sealed file
#   box_install_certificate.sh https://.../box-cert.enc    the same, fetched when online
#
# The sealed file is made by `issue_certificate.sh` when it is given SEAL_WITH: a tar of
# fullchain.pem and privkey.pem, encrypted with a passphrase every box holds in
# /etc/village-well/cert-passphrase. A box never talks to Let's Encrypt and never holds the
# Cloudflare token.
#
# Nothing is installed unless the pair is for this box's name, the key fits the
# certificate, and it lasts longer than the one already here. The web service is restarted
# only when something changed, because it reads the certificate once, at start.
set -eu

NAME="${NAME:-box.villagewellproject.org}"
TLS_DIR="${TLS_DIR:-/library/tls}"
PASSPHRASE="${PASSPHRASE:-/etc/village-well/cert-passphrase}"
SERVICE="${SERVICE:-village-well-web.service}"

source="${1:?usage: box_install_certificate.sh <folder | sealed file | https url>}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
umask 077

case "$source" in
    https://*)
        # No connection is the normal state of a box, and is not an error.
        curl -fsS -m 60 -o "$work/sealed" "$source" || { echo "not online, or nothing there"; exit 0; }
        source="$work/sealed"
        ;;
esac

if [ -d "$source" ]; then
    cp "$source/fullchain.pem" "$source/privkey.pem" "$work/"
else
    openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:$PASSPHRASE" -in "$source" | tar -x -C "$work"
fi

end() { openssl x509 -in "$1" -noout -enddate | cut -d= -f2; }
seconds() { date -u -d "$(end "$1")" +%s; }

openssl x509 -in "$work/fullchain.pem" -noout -checkhost "$NAME" | grep -q "does match" \
    || { echo "refused: that certificate is not for $NAME"; exit 1; }
[ "$(openssl x509 -in "$work/fullchain.pem" -noout -pubkey | sha256sum)" = \
  "$(openssl pkey -in "$work/privkey.pem" -pubout | sha256sum)" ] \
    || { echo "refused: the key does not fit the certificate"; exit 1; }
openssl x509 -in "$work/fullchain.pem" -noout -checkend 0 >/dev/null \
    || { echo "refused: that certificate has already run out"; exit 1; }
if [ -f "$TLS_DIR/fullchain.pem" ] && [ "$(seconds "$work/fullchain.pem")" -le "$(seconds "$TLS_DIR/fullchain.pem")" ]; then
    echo "nothing to do: the certificate here lasts until $(end "$TLS_DIR/fullchain.pem")"
    exit 0
fi

mkdir -p "$TLS_DIR"
# The key first, each under a temporary name: a half-copied pair is never what is served.
for file in privkey.pem fullchain.pem; do
    cp "$work/$file" "$TLS_DIR/.$file.new"
    [ -z "${OWNER:-}" ] || chown "$OWNER" "$TLS_DIR/.$file.new"
    mv "$TLS_DIR/.$file.new" "$TLS_DIR/$file"
done
echo "installed: good until $(end "$TLS_DIR/fullchain.pem")"
if command -v systemctl >/dev/null && systemctl is-enabled "$SERVICE" >/dev/null 2>&1; then
    systemctl restart "$SERVICE"
fi
