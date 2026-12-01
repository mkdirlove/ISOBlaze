#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root: sudo ./install.sh" >&2
    exit 1
fi

PREFIX="/usr/local"
LIBDIR="$PREFIX/lib/usb-iso-flasher"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"

echo "Installing ISOBlaze..."
install -d "$LIBDIR" "$BINDIR" "$APPDIR" "$ICONDIR"

install -m 755 usb_iso_flasher.py "$LIBDIR/usb_iso_flasher.py"
install -m 755 usb-iso-flasher-root "$BINDIR/usb-iso-flasher-root"
install -m 755 usb-iso-flasher-launcher "$BINDIR/usb-iso-flasher"
install -m 644 usb-iso-flasher.desktop "$APPDIR/usb-iso-flasher.desktop"
install -m 644 usb-iso-flasher.svg "$ICONDIR/usb-iso-flasher.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/local/share/icons/hicolor >/dev/null 2>&1 || true
fi

echo "Installed."
echo "Run: sudo usb-iso-flasher"
echo "Or launch 'ISOBlaze' from your application menu."
