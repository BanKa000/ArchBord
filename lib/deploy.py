"""Установка файлов Sever с резервной копией только заменяемых настроек."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime


class Files:
    def __init__(self, base, backups):
        self.base = base
        self.backups = base / backups
        self.snapshot = None

    def backup(self, path):
        if not path.is_symlink() and not path.exists():
            return
        if not path.is_symlink() and not path.is_file():
            raise SystemExit(f"Ожидался файл: {path}")
        if self.snapshot is None:
            self.backups.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-")
            self.snapshot = Path(tempfile.mkdtemp(prefix=stamp, dir=self.backups))
            print(f"Резервная копия: {self.snapshot}", flush=True)
        saved = self.snapshot / path.relative_to(self.base)
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, saved, follow_symlinks=False)

    def put(self, name, data, mode=0o644):
        path = self.base / name
        if not path.is_symlink() and path.is_file():
            if path.stat().st_mode & 0o7777 == mode and path.read_bytes() == data:
                return
        self.backup(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Меняем сам файл (в том числе ссылку), не записывая в её цель.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
            tmp.write(data)
            tmp.close()
            os.chmod(tmp.name, mode)
            os.replace(tmp.name, path)

    def retire(self, name):
        path = self.base / name
        self.backup(path)
        path.unlink(missing_ok=True)


def install_system():
    files = Files(Path("/"), "var/backups/sever")
    locale = Path("/etc/locale.gen")
    locales = subprocess.check_output(["locale", "-a"], text=True).lower().splitlines()
    if "ru_ru.utf8" not in locales:
        lines = locale.read_text().splitlines()
        if not any(line.split()[:1] == ["ru_RU.UTF-8"] for line in lines):
            lines.append("ru_RU.UTF-8 UTF-8")
            files.put("etc/locale.gen", ("\n".join(lines) + "\n").encode())
        subprocess.run(["locale-gen"], check=True)

    theme = Path("sddm/sever")
    for name in (
        "Main.qml", "metadata.desktop", "theme.conf", "night.png", "summit.svg",
        "user.svg", "lock.svg", "restart.svg", "shutdown.svg",
    ):
        files.put(f"usr/share/sddm/themes/sever/{name}", (theme / name).read_bytes())
    files.put("etc/sddm.conf.d/95-sever.conf", Path("sddm/95-sever.conf").read_bytes())


def install_user(happ):
    files = Files(Path.home(), ".local/state/sever/backups")
    config = Path("config")
    for name in (
        "hypr/hyprlock.conf", "rofi/config.rasi", "rofi/sever.rasi",
        "swaync/config.json", "swaync/style.css", "waybar/style.css",
    ):
        files.put(f".config/{name}", (config / name).read_bytes())
    files.put(".local/bin/screenshot", Path("bin/screenshot").read_bytes(), 0o755)

    bar = json.loads((config / "waybar/config").read_text())
    icons = bar["tray"]["icons"]
    if not happ:
        icons.pop("Happ")
    for app, icon in icons.items():
        target = Path(".config/waybar") / icon
        files.put(target, (config / "waybar" / icon).read_bytes())
        icons[app] = str(files.base / target)
    rendered = json.dumps(bar, indent=2, ensure_ascii=False) + "\n"
    files.put(".config/waybar/config", rendered.encode())
    files.retire(".config/waybar/config.jsonc")
    files.put(".config/hypr/hyprland.lua", (config / "hypr/hyprland.lua").read_bytes())
    files.retire(".config/hypr/hyprland.conf")


if __name__ == "__main__":
    if sys.argv[1:] == ["system"] and os.geteuid() == 0:
        install_system()
    elif sys.argv[1:2] == ["user"] and os.geteuid() != 0:
        install_user(sys.argv[2] == "yes")
    else:
        raise SystemExit("Используйте sudo ./install.sh")
