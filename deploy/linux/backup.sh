#!/usr/bin/env bash
# Optional offline backup for instances managed ONLY by planisphere@*.service.
# Requires root for service lifecycle; backup itself runs as the service user.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run through planisphere-backup.service.' >&2; exit 1; }
release=/opt/planisphere/current
mapfile -t active < <(systemctl list-units 'planisphere@*.service' --state=active --no-legend --plain | awk '{print $1}')
resume() { if ((${#active[@]})); then systemctl start "${active[@]}"; fi; }
trap resume EXIT
if ((${#active[@]})); then systemctl stop "${active[@]}"; fi
runuser -u planisphere -- env GALLERY_INSTANCE_ROOT=/var/lib/planisphere \
    PYTHONPATH="$release:$release/server" PYTHONDONTWRITEBYTECODE=1 \
    "$release/.venv/bin/python" -m app.maintenance.backup \
    --destination /var/lib/planisphere/backups --confirm-stopped
# A separate off-host copy must transfer each complete manifest and its files.
# Do not expire old backups automatically until restore/retention is agreed.
