"""Install a marked Hyprland launch block without replacing user settings."""
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile


def install(path, block, start, end):
    original = path.read_text()
    pattern = re.compile(r"(?m)^"+re.escape(start)+r"\n[\s\S]*?^"+re.escape(end)+r"\n?")
    # Bind overrides must run after the user's original bindings.
    if pattern.search(original):
        stripped = pattern.sub("", original, count=1)
    else:
        stripped = original
    updated = stripped.rstrip("\n") + "\n\n" + block
    if updated == original:
        return
    real = path.resolve()
    mode = stat.S_IMODE(real.stat().st_mode)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=real.parent, delete=False) as handle:
        scratch=Path(handle.name)
        try:
            handle.write(updated)
            handle.flush()
            os.fchmod(handle.fileno(),mode)
            scratch.replace(real)
        finally:
            scratch.unlink(missing_ok=True)


def main():
    directory, launcher = Path(sys.argv[1]), sys.argv[2]
    command=shlex.quote(launcher)
    modern=directory / "hyprland.lua"
    legacy=directory / "hyprland.conf"
    if modern.is_file():
        start,end="-- BEGIN ARCH DASHBOARD","-- END ARCH DASHBOARD"
        lua=json.dumps(command+" --no-workspace-switch",ensure_ascii=False)
        block = (
            f'{start}\n'
            'hl.unbind("SUPER + q")\n'
            'hl.unbind("SUPER + Q")\n'
            'hl.bind("SUPER + Q", hl.dsp.exec_cmd("kitty"), { description = "Приложения | Терминал Kitty" })\n'
            'hl.on("hyprland.start", function()\n'
            f'    hl.exec_cmd({lua}, {{ workspace = "1" }})\n'
            'end)\n'
            f'{end}\n'
        )
        chosen=modern
    elif legacy.is_file():
        start,end="# BEGIN ARCH DASHBOARD","# END ARCH DASHBOARD"
        block=(f'{start}\nunbind = SUPER, Q\nbind = SUPER, Q, exec, kitty\nexec-once = [workspace 1] {command} --no-workspace-switch\n{end}\n')
        chosen=legacy
    else:
        print("Конфигурация Hyprland не найдена. Дашборд доступен из меню приложений.")
        return
    install(chosen,block,start,end)
    style = directory.parent / "waybar" / "style.css"
    if style.is_file():
        start, end = "/* BEGIN ARCHBORD SPACING */", "/* END ARCHBORD SPACING */"
        modules = ("cpu", "memory", "pulseaudio", "network", "language", "battery", "tray")
        selectors = ",\n".join(".modules-right #" + name for name in modules)
        install(style, f"{start}\n{selectors} {{ margin-left: 4px; margin-right: 4px; }}\n{end}\n", start, end)
    print(f"Автозапуск на воркспейсе 1 добавлен в {chosen}")


if __name__=="__main__":
    main()
