# ISOBlaze

> A modern, no-nonsense Linux ISO-to-USB flasher powered by `dd`.

ISOBlaze is a lightweight desktop app for writing Linux ISO images to USB drives. It wraps the raw power of `dd` in a clean, modern GUI with safety checks so you can flash confidently.

## Features

- **Modern dark UI** — clean CustomTkinter interface with a polished dark theme.
- **Root required** — enforces `sudo/root` before launch for safe device access.
- **USB-only targeting** — lists removable/USB whole disks, not random partitions.
- **Type-to-confirm safety** — you must type the exact target device path before flashing.
- **Auto unmount** — unmounts mounted partitions on the target device.
- **Live dd progress** — runs `dd ... status=progress conv=fsync` and streams output to the log.
- **Sync on finish** — flushes writes before reporting success.
- **Linux installer** — includes `install.sh`, desktop entry, and icon.

## Screenshot / UI Flow

1. Select a Linux `.iso` image.
2. Pick a removable USB device.
3. Type the device path to confirm (e.g., `/dev/sdb`).
4. Flash and watch live progress.

## Requirements

- Linux
- Python 3
- Python packages: `customtkinter`, `Pillow` (`pip install customtkinter pillow`)
- Tkinter (`python3-tk` on Debian/Ubuntu)
- System tools: `lsblk`, `dd`, `sync`, `umount`
- Root privileges (`sudo`)

## Quick Start

Run from source:

```bash
sudo python3 isoblaze.py
```

## Install

```bash
cd /home/x/ISOBlaze
sudo ./install.sh
```

Installs:

- `/usr/local/lib/isoblaze/isoblaze.py`
- `/usr/local/lib/isoblaze/isoblaze.png`
- `/usr/local/bin/isoblaze` (launcher)
- `/usr/local/bin/isoblaze-root` (root helper)
- `/usr/local/share/applications/isoblaze.desktop`
- `/usr/local/share/icons/hicolor/scalable/apps/isoblaze.svg`

Launch:

```bash
sudo isoblaze
```

Or open **ISOBlaze** from your application menu.

## Uninstall

```bash
sudo ./uninstall.sh
```

## Safety Warning

`dd` overwrites the selected device completely. **All data on the target USB device will be erased.** Double-check the device path before confirming.

## Project Name

**ISOBlaze** — because flashing ISOs should feel fast, sharp, and controlled.
