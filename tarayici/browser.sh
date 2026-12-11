#!/bin/sh
set -eu
until xdpyinfo -display :0 >/dev/null 2>&1; do sleep 1; done
# A restarted container has a new hostname; Chromium would refuse the profile's stale lock.
rm -f /data/browser/profile/SingletonLock /data/browser/profile/SingletonSocket /data/browser/profile/SingletonCookie
exec dbus-run-session -- chromium \
    --user-data-dir=/data/browser/profile \
    --no-first-run --no-default-browser-check --disable-dev-shm-usage \
    --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222 \
    --remote-allow-origins=http://localhost \
    --lang=tr-TR --start-maximized \
    'https://www.amazon.com.tr/gp/cart/view.html'
