#!/bin/bash
# Remove o Big MisteRdeck do seu usuário. A configuração fica; --purge também a apaga.
set -euo pipefail
enabled=false
if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    systemctl --user is-enabled --quiet big-misterdeck.service 2>/dev/null && enabled=true
    systemctl --user disable --now big-misterdeck.service 2>/dev/null || true
fi
data="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/big-misterdeck.service" "$HOME/.local/bin/big-misterdeck" \
    "$HOME/.local/bin/big-misterdeck-gui" "$data/applications/io.github.ruscher.bigmisterdeck.desktop" \
    "$data/icons/hicolor/scalable/apps/io.github.ruscher.bigmisterdeck.svg"
rm -rf "$data/big-misterdeck"
command -v systemctl >/dev/null && systemctl --user daemon-reload 2>/dev/null || true
if [ "${1:-}" = "--purge" ]; then
    rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/big-misterdeck"
fi
echo "Big MisteRdeck removido do seu usuário."
# With the package installed, its own service takes over where this copy's was on.
if $enabled && [ -e /usr/lib/systemd/user/big-misterdeck.service ]; then
    if systemctl --user enable --now big-misterdeck.service; then
        echo "O serviço do pacote big-misterdeck segue ligado."
    else
        echo "Ligue o serviço do pacote com: systemctl --user enable --now big-misterdeck" >&2
        exit 1
    fi
fi
