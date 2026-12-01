#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root: sudo ./install.sh" >&2
    exit 1
fi

PREFIX="/usr/local"
LIBDIR="$PREFIX/lib/isoblaze"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"

echo "Installing ISOBlaze..."
install -d "$LIBDIR" "$BINDIR" "$APPDIR" "$ICONDIR"

install -m 755 isoblaze.py "$LIBDIR/isoblaze.py"
install -m 644 isoblaze.png "$LIBDIR/isoblaze.png"
install -m 755 isoblaze-root "$BINDIR/isoblaze-root"
install -m 755 isoblaze-launcher "$BINDIR/isoblaze"
install -m 644 isoblaze.desktop "$APPDIR/isoblaze.desktop"
install -m 644 isoblaze.svg "$ICONDIR/isoblaze.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/local/share/icons/hicolor >/dev/null 2>&1 || true
fi

echo "Installed."
echo "Run: sudo isoblaze"
echo "Or launch 'ISOBlaze' from your application menu."
