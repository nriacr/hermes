# Sourced by install_rpi.sh and rollback_rpi.sh: an explicitly empty HA_HOST stops the run (unset is fine).
if [ "${HA_HOST+x}" = x ] && [ -z "$HA_HOST" ]; then
  printf 'HA_HOST boş verildi; Home Assistant adresi belirlenemedi, işlem durduruldu.\n' >&2
  exit 1
fi
