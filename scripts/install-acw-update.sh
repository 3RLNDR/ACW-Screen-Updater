#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
test "$(id -u)" = 0
test "$(hostname -s)" = displaypi
base=/opt/acw-screen-updater
state=/var/lib/acw-releases
units=/etc/systemd/system
test -d "$base/public/cache"
test -s "$base/public/slides.json"
test -x "$base/.venv/bin/python"
systemctl is-active --quiet acw-display.service
for tool in git node runuser; do command -v "$tool"; done
runuser -u pi -- env XDG_RUNTIME_DIR=/run/user/$(id -u pi) systemctl --user is-active display-kiosk.service
install -d -m 755 "$state" /usr/local/lib
if ! test -f "$state/active"; then echo original > "$state/active"; fi
install -m 644 scripts/acw_update.py /usr/local/lib/acw-update.py
install -m 644 systemd/acw-{recover.service,update.service,update.timer} "$units/"
for service in display refresh; do
    module=$service
    if [ "$service" = display ]; then module=web; fi
    dir="$units/acw-$service.service.d"
    install -d -m 755 "$dir"
    cat > "$dir/90-release.conf" <<EOF
[Unit]
Requires=acw-recover.service
After=acw-recover.service

[Service]
User=pi
Group=pi
Environment=ACW_BIND=0.0.0.0
EnvironmentFile=-/etc/acw-display.env
ExecStart=
ExecStart=/usr/bin/python3 -I /usr/local/lib/acw-update.py $module
EOF
done
systemctl daemon-reload
systemctl start acw-recover.service
systemctl enable --now acw-update.timer
systemctl list-timers acw-update.timer
