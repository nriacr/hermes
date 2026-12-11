"""Select/restore existing Pi backups without creating backups or exposing secrets."""

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess

APP = "769724e3_hermes"
REQUIRED_FOLDERS = {"share", "ssl", "media"}
MAX_INSTALL_AGE_HOURS = 36  # shared backup rule: an env var may only lower this, never raise it


def capture(args, stdin_text=None):
    result = subprocess.run(args, capture_output=True, text=True, input=stdin_text)
    if result.returncode:
        raise ValueError("Yedek yönetimi tamamlanamadı; gizli bağlantı ayrıntıları gösterilmedi.")
    return result.stdout


def valid_backup(data, require_protected=False):
    has_app = any(item.get("slug") == APP for item in data.get("addons", []))
    complete = data.get("type") == "full" or (
        data.get("homeassistant") and REQUIRED_FOLDERS.issubset(data.get("folders") or [])
    )
    return bool(has_app and complete and (data.get("protected") or not require_protected))


def backup_info(helper, slug):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError("Geçersiz yedek kodu.")
    return json.loads(capture([helper, f"ha backups info {slug} --raw-json"]))["data"]


def backup_age_hours(date, now=None):
    """Hours since the backup's ISO date; a date without a zone counts as UTC."""
    moment = datetime.fromisoformat(str(date).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - moment).total_seconds() / 3600


def newest_backup(helper, require_protected=False):
    backups = json.loads(capture([helper, "ha backups list --raw-json"]))["data"]["backups"]
    for item in sorted(backups, key=lambda item: item["date"], reverse=True):
        if valid_backup(backup_info(helper, item["slug"]), require_protected):
            return item["slug"]
    raise ValueError("Hermes'i içeren tam kapsamlı bir yedek bulunamadı; kurulum durduruldu.")


def finite_hours(text):
    """A finite, positive hour limit; nan/inf would silently disable the age check."""
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("Yedek yaş sınırı sonlu ve pozitif bir saat olmalı.")
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup")
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--date", action="store_true", help="print the backup's date")
    parser.add_argument("--max-age-hours", type=finite_hours,
                        help="stop when the selected backup is older (rollback would lose newer data)")
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[2]
    helper = os.environ.get("HA_SSH_HELPER", str(workspace / "bin/ha-ssh"))
    install_check = args.max_age_hours is not None and not args.restore
    slug = args.backup or newest_backup(helper, install_check)
    data = backup_info(helper, slug)
    if not valid_backup(data, install_check):
        raise ValueError("Yedek tam kapsamlı, şifreli (korumalı) değil veya Hermes'i içermiyor.")
    if install_check:
        limit = min(args.max_age_hours, MAX_INSTALL_AGE_HOURS)
        try:
            age = backup_age_hours(data["date"])
        except (KeyError, ValueError):
            raise ValueError("Yedek tarihi okunamadı.") from None
        if age > limit:
            raise ValueError("Yedek çok eski.")
    if args.restore:
        password_arg, stdin_text = "", None
        if data.get("protected"):
            config = json.loads(capture([str(workspace / "bin/ha-ws"), "rpc", "backup/config/info"]))
            password = config["config"]["create_backup"].get("password")
            if not password:
                raise ValueError("Şifreli yedeğin geri yükleme anahtarı bulunamadı.")
            # The key travels over stdin, so it never appears in this Mac's process list or in the ssh command text.
            if "\n" in str(password):
                raise ValueError("Şifreli yedeğin geri yükleme anahtarı geçersiz.")
            password_arg = ' --password "$HA_BACKUP_KEY"'
            stdin_text = str(password) + "\n"
        read_key = "read -r HA_BACKUP_KEY && " if stdin_text else ""
        capture([helper, f"{read_key}ha backups restore {slug} --app {APP} --homeassistant=false --no-progress{password_arg}"],
                stdin_text)
        print("Hermes geri yükleme işlemi tamamlandı.")
    elif args.date:
        print(data["date"])
    elif args.version:
        print(next(item["version"] for item in data["addons"] if item["slug"] == APP))
    else:
        print(slug)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        if str(exc) == "Yedek çok eski.":
            raise SystemExit("En yeni Hermes yedeği izin verilen süreden eski; kurulum durduruldu. "
                             "Günlük yedeğin çalıştığını kontrol et.") from None
        raise SystemExit("Yedek doğrulaması veya geri yükleme başarısız; kurulum/geri yükleme durduruldu.") from None
