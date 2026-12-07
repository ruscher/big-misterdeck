#!/bin/sh
# Builds what install.sh and the PKGBUILD install, under the directory given:
#   locale/<lang>/LC_MESSAGES/big-misterdeck.mo, applications/*.desktop, metainfo/*.metainfo.xml
set -eu
out=$(realpath -m "$1")
cd "$(dirname "$0")"
id=io.github.ruscher.bigmisterdeck
mkdir -p "$out/applications" "$out/metainfo"
while read -r lang; do
    mkdir -p "$out/locale/$lang/LC_MESSAGES"
    msgfmt --check -o "$out/locale/$lang/LC_MESSAGES/big-misterdeck.mo" "$lang.po"
done < LINGUAS
msgfmt --desktop -d . --template="../data/$id.desktop.in" -o "$out/applications/$id.desktop"
msgfmt --xml -d . --template="../data/$id.metainfo.xml.in" -o "$out/metainfo/$id.metainfo.xml"
