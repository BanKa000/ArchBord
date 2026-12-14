#!/usr/bin/bash
set -euo pipefail
export PATH=/usr/bin:/bin
umask 022

die() {
    printf 'Ошибка: %s\n' "$*" >&2
    exit 1
}

if (( EUID != 0 )) || [[ ! ${SUDO_UID:-} =~ ^[1-9][0-9]*$ || -z ${SUDO_USER:-} ]]; then
    die 'Запустите из учётной записи обычного пользователя: sudo ./install.sh'
fi
IFS=: read -r user _ uid _ _ home _ < <(getent passwd "$SUDO_UID") ||
    die 'Не удалось определить пользователя sudo.'
[[ $user == "$SUDO_USER" && $uid == "$SUDO_UID" && $home == /* && -d $home ]] ||
    die 'Проверьте учётную запись и домашний каталог пользователя sudo.'
[[ -f /etc/arch-release && -x /usr/bin/pacman ]] || die 'Необходим установленный Arch Linux.'
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

as_user() {
    sudo -H -u "$user" -- "$@"
}

printf 'Sever · Arch Linux · пользователь %s\n' "$user"
(( $# <= 1 )) || die 'Запуск: sudo ./install.sh [--with-happ|--without-happ]'
case ${1:-} in
    --with-happ) happ=yes ;;
    --without-happ) happ=no ;;
    '')
        read -r -p 'Установить Happ VPN без настроек подключения? [д/Н] ' answer || answer=
        case ${answer,,} in
            д|да|y|yes) happ=yes ;;
            *) happ=no ;;
        esac
        ;;
    *) die 'Запуск: sudo ./install.sh [--with-happ|--without-happ]' ;;
esac

packages=(
    hyprland hyprlock uwsm xdg-desktop-portal-hyprland xdg-desktop-portal-gtk
    polkit-kde-agent qt6-wayland sddm qt6-declarative qt6-svg xorg-server
    waybar swaync rofi kitty dolphin firefox xdg-utils
    adwaita-fonts ttf-nerd-fonts-symbols ttf-nerd-fonts-symbols-mono breeze-icons
    networkmanager network-manager-applet nm-connection-editor
    pipewire pipewire-alsa pipewire-pulse wireplumber pavucontrol playerctl brightnessctl
    grim slurp libnotify wl-clipboard
    nodejs npm go git base-devel gdb python lua vim htop wget curl
)

printf '\n[1/4] Пакеты Arch Linux\n'
# pacman -T учитывает альтернативных поставщиков, например nodejs-lts-*.
# Код 127 означает, что есть неудовлетворённые зависимости.
missing=$(pacman -T "${packages[@]}") || [[ $? == 127 ]] || die 'Ошибка проверки пакетов.'
if [[ -n $missing ]]; then
    mapfile -t targets <<< "$missing"
    printf 'Недостающих пакетов: %d. Pacman также предложит обновить систему.\n' "${#targets[@]}"
    pacman -Syu --needed "${targets[@]}"
else
    printf 'Все пакеты из официальных репозиториев уже установлены.\n'
fi

printf '\n[2/4] Пакеты AUR\n'
install_aur() {
    local package=$1 checkout=$work/$1
    if pacman -T "$package" >/dev/null; then
        printf '%s уже установлен.\n' "$package"
        return
    fi

    printf 'Сборка %s от имени %s\n' "$package" "$user"
    if ! as_user git clone --depth 1 "https://aur.archlinux.org/$package.git" "$checkout"; then
        printf 'AUR недоступен. Использую зеркало archlinux/aur.\n'
        checkout=$work/mirror-$package
        as_user git clone --depth 1 --single-branch --branch "$package" \
            https://github.com/archlinux/aur.git "$checkout"
    fi
    (cd "$checkout" && as_user makepkg -si --needed)
}

work=$(as_user mktemp -d /tmp/sever.XXXXXXXX)
trap 'as_user rm -rf -- "$work"' EXIT
install_aur yay
if [[ $happ == yes ]]; then
    install_aur happ-desktop-bin
fi

printf '\n[3/4] Проверка Hyprland и установка оформления\n'
# При запуске из TTY через sudo может не быть каталога сеанса Wayland.
if ! result=$(as_user env XDG_RUNTIME_DIR="$work" Hyprland --verify-config \
        -c "$PWD/config/hypr/hyprland.lua" 2>&1); then
    printf '%s\n' "$result" >&2
    die 'Hyprland не принял конфигурацию. Проверьте версию и обновите Arch Linux.'
fi
printf 'Конфигурация Hyprland прошла проверку.\n'
python -I lib/deploy.py system
as_user python -I lib/deploy.py user "$happ"

printf '\n[4/4] Службы при следующей загрузке\n'
if systemctl is-enabled --quiet NetworkManager.service; then
    printf 'NetworkManager уже включён.\n'
elif systemctl is-enabled --quiet systemd-networkd.service dhcpcd.service iwd.service; then
    printf 'Обнаружена другая сетевая служба. Для меню Wi-Fi потребуется NetworkManager.\n'
else
    systemctl enable NetworkManager.service
fi

dm=/etc/systemd/system/display-manager.service
if [[ -L $dm && $(readlink -f "$dm") != */sddm.service ]]; then
    printf 'Включён другой экран входа. Для перехода на Sever: sudo systemctl enable --force sddm.service\n'
else
    systemctl enable sddm.service
fi
printf '\nГотово. Перезагрузите компьютер и выберите сеанс Hyprland. Меню приложений: Super+R.\n'
