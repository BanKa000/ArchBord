#!/usr/bin/env bash
set -euo pipefail

if (( EUID == 0 )); then
  printf '%s\n' 'Запусти установщик от обычного пользователя.' >&2
  exit 1
fi

install_dependencies=0
hyprland_integration=1
for option in "$@"; do
  case "$option" in
    --deps) install_dependencies=1 ;;
    --no-hyprland) hyprland_integration=0 ;;
    *) printf 'Неизвестный параметр: %s\n' "$option" >&2; exit 1 ;;
  esac
done
gtk_available() {
  /usr/bin/python3 -c 'import gi, cairo; gi.require_version("Gtk", "3.0"); gi.require_foreign("cairo"); from gi.repository import Gtk' > /dev/null 2>&1
}
if ! gtk_available; then
  if (( install_dependencies )); then
    sudo pacman -S --needed gtk3 python-gobject python-cairo
    gtk_available || { printf '%s\n' 'GTK всё ещё недоступен.' >&2; exit 1; }
  else
    printf '%s\n' 'Нужны gtk3, python-gobject и python-cairo. Для установки зависимостей запусти ./install.sh --deps.' >&2
    exit 1
  fi
fi

source_path="$(cd -- "$(dirname -- "$0")" && pwd)"
data_path="${XDG_DATA_HOME:-$HOME/.local/share}"
config_path="${XDG_CONFIG_HOME:-$HOME/.config}"
app_path="$data_path/arch-dashboard"
bin_path="${ARCH_DASHBOARD_BIN_DIR:-$HOME/.local/bin}"
install -d -m 700 "$app_path" "$config_path/arch-dashboard"
install -d "$bin_path" "$data_path/applications"
install -m 644 "$source_path/"{dashboard.py,backend.py,agent.py,style.css,README.md} "$app_path/"
config_file="$config_path/arch-dashboard/config.json"
if [[ ! -e "$config_file" ]]; then
  install -m 600 "$source_path/config.example.json" "$config_file"
fi
cat > "$bin_path/arch-dashboard" <<'LAUNCH'
#!/usr/bin/env bash
set -euo pipefail
app="${XDG_DATA_HOME:-$HOME/.local/share}/arch-dashboard/dashboard.py"
if [[ "${1:-}" == "--no-workspace-switch" ]]; then
  shift
elif [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] && command -v hyprctl >/dev/null; then
  if ! hyprctl eval 'hl.dispatch(hl.dsp.focus({ workspace = "1" }))' 2>/dev/null | grep -qx 'ok'; then
    hyprctl dispatch workspace 1 > /dev/null 2>&1 || true
  fi
fi
exec /usr/bin/python3 "$app" "$@"
LAUNCH
chmod 755 "$bin_path/arch-dashboard"
exec_path="${bin_path//\\/\\\\}/arch-dashboard"
exec_path="${exec_path//\"/\\\"}"
exec_path="${exec_path//%/%%}"
printf '[Desktop Entry]\nType=Application\nName=Arch Dashboard\nExec="%s"\nIcon=utilities-system-monitor\nTerminal=false\nCategories=System;Monitor;\nStartupWMClass=org.archdashboard.Dashboard\n' "$exec_path" > "$data_path/applications/org.archdashboard.Dashboard.desktop"
if (( hyprland_integration )); then
  /usr/bin/python3 "$source_path/integrate.py" "$config_path/hypr" "$bin_path/arch-dashboard"
fi
printf 'Готово. Запуск: %s/arch-dashboard\n' "$bin_path"
