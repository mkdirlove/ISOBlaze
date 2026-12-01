#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root: sudo ./uninstall.sh" >&2
    exit 1
fi

PREFIX="/usr/local"
rm -f "$PREFIX/bin/usb-iso-flasher"
rm -f "$PREFIX/bin/usb-iso-flasher-root"
rm -rf "$PREFIX/lib/usb-iso-flasher"
rm -f "$PREFIX/share/applications/usb-iso-flasher.desktop"
rm -f "$PREFIX/share/icons/hicolor/scalable/apps/usb-iso-flasher.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$PREFIX/share/applications" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f "$PREFIX/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Uninstalled ISOBlaze."
