#!/bin/sh
set -eu
umask 077
mkdir -p /data/browser /run/browser /tmp/.X11-unix /share/hermes-cart
chown browser:browser /data/browser /run/browser /share/hermes-cart
chmod 700 /data/browser /run/browser /share/hermes-cart
chmod 1777 /tmp/.X11-unix
exec supervisord -n -c /etc/supervisor/browser.conf
