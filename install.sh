#!/bin/bash
# Instala o Big MisteRdeck para o seu usuário (sem root):
#   ~/.local/share/big-misterdeck   programa
#   ~/.local/bin/big-misterdeck     comando
#   ~/.config/systemd/user          serviço que inicia com a sessão
set -euo pipefail
cd "$(dirname "$0")"

missing=()
for tool in python3 aseqdump; do command -v "$tool" >/dev/null || missing+=("$tool"); done
command -v pactl >/dev/null || command -v wpctl >/dev/null || missing+=("pactl ou wpctl")
if [ ${#missing[@]} -gt 0 ]; then
    echo "Faltam: ${missing[*]}" >&2
    echo "Arch/BigLinux/Manjaro: sudo pacman -S --needed python alsa-utils libpulse playerctl" >&2
    echo "Debian/Ubuntu:         sudo apt install python3 alsa-utils pulseaudio-utils playerctl" >&2
    echo "Fedora:                sudo dnf install python3 alsa-utils pulseaudio-utils playerctl" >&2
    exit 1
fi
python3 -c 'import tomllib' 2>/dev/null || { echo "Precisa do Python 3.11 ou mais novo." >&2; exit 1; }
command -v playerctl >/dev/null || echo "Aviso: sem playerctl os botões de mídia não fazem nada."
if [ -e /usr/bin/big-misterdeck ]; then
    echo "Aviso: o pacote big-misterdeck também está instalado. Esta cópia em ~/.local roda no lugar dele" \
        "para o seu usuário e não muda quando o pacote é atualizado; ./uninstall.sh volta ao pacote."
fi

share="${XDG_DATA_HOME:-$HOME/.local/share}/big-misterdeck"
bin="$HOME/.local/bin"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$share" "$bin" "$units"
rm -rf "$share/bigmisterdeck"
cp -r bigmisterdeck "$share/"
find "$share" -name __pycache__ -prune -exec rm -rf {} +
install -m 755 big-misterdeck "$bin/big-misterdeck"
install -m 644 data/big-misterdeck.service "$units/big-misterdeck.service"

# The window is optional: the service runs without GTK.
data="${XDG_DATA_HOME:-$HOME/.local/share}"
id=io.github.ruscher.bigmisterdeck
gui_missing=()
# libadwaita 1.7 (Adw.WrapBox) and GTK 4.16 (CSS variables) are the oldest the window runs on.
python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk
raise SystemExit(Adw.get_minor_version() < 7 or Gtk.get_minor_version() < 16)' \
    2>/dev/null || gui_missing+=("GTK 4.16 e libadwaita 1.7, ou mais novos, para Python")
python3 -c 'import tomlkit' 2>/dev/null || gui_missing+=("tomlkit")
command -v msgfmt >/dev/null || gui_missing+=("msgfmt (gettext)")
if [ ${#gui_missing[@]} -eq 0 ]; then
    build=$(mktemp -d)
    trap 'rm -rf "$build"' EXIT
    po/build.sh "$build"
    rm -rf "$share/locale"
    cp -r "$build/locale" "$share/"
    install -m 755 big-misterdeck-gui "$bin/big-misterdeck-gui"
    mkdir -p "$data/applications"
    sed "s|^Exec=.*|Exec=\"$bin/big-misterdeck-gui\"|" "$build/applications/$id.desktop" > "$data/applications/$id.desktop"
    install -Dm 644 "data/$id.svg" "$data/icons/hicolor/scalable/apps/$id.svg"
    echo "Janela de configuração: Big MisteRdeck no menu de aplicativos."
else
    echo "Sem a janela de configuração; para ela faltam: ${gui_missing[*]}"
    echo "Arch/BigLinux/Manjaro: sudo pacman -S --needed gtk4 libadwaita python-gobject python-tomlkit gettext"
fi

"$bin/big-misterdeck" --check || true
if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user enable big-misterdeck.service
    systemctl --user restart big-misterdeck.service
    echo "Serviço ativo: systemctl --user status big-misterdeck"
else
    echo "Sem systemd de usuário: rode \"big-misterdeck\" na sua sessão."
fi
echo "Configuração: big-misterdeck --write-config (cria ~/.config/big-misterdeck/config.toml)"
