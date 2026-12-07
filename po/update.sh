#!/bin/sh
# Refreshes po/big-misterdeck.pot from the files in po/POTFILES and merges it into each catalog in po/LINGUAS.
set -eu
cd "$(dirname "$0")"
xgettext --from-code=UTF-8 --keyword=_ --keyword=N_ --keyword=ngettext:1,2 --add-location=file \
    --package-name=big-misterdeck --directory=.. --files-from=POTFILES -o big-misterdeck.pot
while read -r lang; do
    msgmerge --quiet --update --backup=none --add-location=file "$lang.po" big-misterdeck.pot
done < LINGUAS
