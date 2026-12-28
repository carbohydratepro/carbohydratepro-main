#!/usr/bin/env bash
# Stage reviewed files. Start the timer separately after an independent recovery test.
set -euo pipefail
[[ "$EUID" == 0 ]]
cd "$(dirname "$0")"
config=/etc/carbohydratepro/db-backup
[[ ! -L "$config" && "$(stat -c %u:%g:%a "$config")" == 0:0:700 ]]
for f in credentials storage.json recovery.pub sender.pem sender.pub; do
    path="$config/$f"
    [[ -s "$path" && ! -L "$path" && "$(stat -c %u:%g:%a "$path")" == 0:0:600 ]]
done
[[ ! -e "$config/recovery.pem" ]]
/usr/bin/python3 -IB -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM'
target=/usr/local/libexec/carbohydratepro/db_backup
install -d -m 0755 "$target"
for f in backup.py verify.sh alert.sh; do
    install -m 0644 "db_backup/$f" "$target/$f"
done
for f in systemd/carbohydratepro-db-backup{.timer,.service,-alert.service}; do
    install -m 0644 "$f" /etc/systemd/system/
done
systemd-analyze verify /etc/systemd/system/carbohydratepro-db-backup{.timer,.service,-alert.service}
systemctl daemon-reload
echo "Staged. Test backup and independent recovery before enabling the timer."
