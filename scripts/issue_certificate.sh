#!/bin/sh
# Get the HTTPS certificate every box serves, on a machine that has internet.
#
# Run once, on 13 December 2026, on the AWS build machine (Debian, certbot 2.1.0): a test
# certificate with STAGING=1, then the real one, which runs out on 13 March 2027. Run it
# on a machine with internet (not the development Mac, and not a box) that has certbot and
# python3-certbot-dns-cloudflare.
#
#   scripts/issue_certificate.sh cloudflare ~/secrets/cloudflare.ini
#
# The domain is registered at Cloudflare and its DNS is hosted there, so the plugin is
# `cloudflare` (the certbot-dns-cloudflare package). The credentials file is one line,
#   dns_cloudflare_api_token = <token>
# readable only by its owner (chmod 600). Make the token in the Cloudflare dashboard with
# one permission, Zone / DNS / Edit, limited to villagewellproject.org.
#
# The first argument is a certbot DNS plugin name (cloudflare, route53, porkbun, ...). The
# second is that plugin's credentials file, for plugins that take one. The result is
# fullchain.pem and privkey.pem in $OUT (default ./tls-out), which go to /library/tls/ on
# each box. privkey.pem is a secret: do not commit it and do not email it.
#
# Run it again before the certificate runs out. Let's Encrypt lifetimes: 90 days now,
# 64 days from 10 February 2027, 45 days from 16 February 2028. Renew at two thirds of it.
set -eu

NAME="${NAME:-box.villagewellproject.org}"
OUT="${OUT:-./tls-out}"
STATE="${STATE:-./certbot-state}"

plugin="${1:?usage: issue_certificate.sh <certbot dns plugin> [credentials file]}"
credentials="${2:-}"

set -- certonly --non-interactive --agree-tos --register-unsafely-without-email \
    --config-dir "$STATE/config" --work-dir "$STATE/work" --logs-dir "$STATE/logs" \
    --preferred-challenges dns "--dns-$plugin" -d "$NAME"
if [ -n "$credentials" ]; then
    set -- "$@" "--dns-$plugin-credentials" "$credentials"
fi
# STAGING=1 asks Let's Encrypt's test service, whose certificates no browser trusts. Use it
# for the first run, so a mistake does not count against the real service's rate limits.
if [ -n "${STAGING:-}" ]; then
    set -- "$@" --test-cert
fi

certbot "$@"

umask 077
mkdir -p "$OUT"
cp -L "$STATE/config/live/$NAME/fullchain.pem" "$STATE/config/live/$NAME/privkey.pem" "$OUT/"
# SEAL_WITH=<passphrase file> also writes box-cert.enc: both files in one, encrypted with the
# passphrase every box holds, for `box_install_certificate.sh` to open. That file can sit
# on a public web address or a stick; the two .pem files cannot.
if [ -n "${SEAL_WITH:-}" ]; then
    tar -c -C "$OUT" fullchain.pem privkey.pem \
        | openssl enc -aes-256-cbc -pbkdf2 -pass "file:$SEAL_WITH" -out "$OUT/box-cert.enc"
    echo "Sealed copy for boxes: $OUT/box-cert.enc"
fi
echo "Certificate for $NAME is in $OUT. Copy both files to /library/tls/ on each box and"
echo "start the web tool with --domain $NAME"
openssl x509 -in "$OUT/fullchain.pem" -noout -enddate 2>/dev/null || true
