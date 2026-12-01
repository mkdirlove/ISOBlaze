#!/usr/bin/env python3
"""Modern GUI USB ISO flasher using dd.

Must be run as root/sudo.
"""

import json
import os
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


APP_TITLE = "ISOBlaze"
APP_SUBTITLE = "A modern Linux ISO-to-USB flasher powered by dd"
BG = "#0f172a"
PANEL = "#111827"
PANEL_ALT = "#1f2937"
TEXT = "#e5e7eb"
MUTED = "#9ca3af"
ACCENT = "#22c55e"
ACCENT_DARK = "#16a34a"
DANGER = "#ef4444"
BORDER = "#334155"
ENTRY_BG = "#0b1220"


def run_cmd(cmd, **kwargs):
    return subprocess.run(cmd, text=True, capture_output=True, **kwargs)


def list_usb_disks():
    proc = run_cmd([
        "lsblk", "-J", "-b",
        "-o", "NAME,PATH,SIZE,MODEL,TRAN,RM,TYPE,MOUNTPOINT,FSTYPE,LABEL,VENDOR"
    ])
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "lsblk failed")

    data = json.loads(proc.stdout or "{}")
    disks = []

    def walk(devices):
        for dev in devices:
            if dev.get("type") == "disk":
                tran = (dev.get("tran") or "").lower()
                rm = str(dev.get("rm")).lower() in ("1", "true")
                if rm or tran == "usb":
                    disks.append(dev)
            for child in dev.get("children", []) or []:
                if child.get("type") == "disk":
                    tran = (child.get("tran") or "").lower()
                    rm = str(child.get("rm")).lower() in ("1", "true")
                    if rm or tran == "usb":
                        disks.append(child)

    walk(data.get("blockdevices", []) or [])
    seen = set()
    uniq = []
    for d in disks:
        p = d.get("path") or f"/dev/{d.get('name')}"
        if p not in seen:
            seen.add(p)
            uniq.append(d)
    return uniq


def fmt_size(num_bytes):
    try:
        n = float(num_bytes)
    except Exception:
        return "?"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def device_partitions(dev):
    parts = []
    for child in dev.get("children", []) or []:
        if child.get("type") in ("part", "loop"):
            parts.append(child)
        parts.extend(device_partitions(child))
    seen = set()
    out = []
    for p in parts:
        path = p.get("path") or f"/dev/{p.get('name')}"
        if path not in seen:
            seen.add(path)
            out.append(p)
    return out


class FlasherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x720")
        self.minsize(900, 640)
        self.configure(bg=BG)

        self.iso_var = tk.StringVar()
        self.device_var = tk.StringVar(value="No device selected")
        self.status_var = tk.StringVar(value="Ready. Select an ISO and a USB device.")
        self.confirm_var = tk.StringVar()
        self.devices = []
        self.log_queue = queue.Queue()
        self.flash_thread = None
        self.flashing = False

        self._setup_style()
        self._build_ui()
        self.refresh_devices()
        self.after(100, self._drain_log_queue)

    def _setup_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=BG, foreground=TEXT, fieldbackground=ENTRY_BG, font=("Segoe UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Card.TLabelframe", background=PANEL, foreground=TEXT, bordercolor=BORDER, relief="solid")
        style.configure("Card.TLabelframe.Label", background=PANEL, foreground=TEXT, font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
        style.configure("Danger.TLabel", background=PANEL, foreground=DANGER, font=("Segoe UI", 10, "bold"))
        style.configure("TButton", padding=(12, 8), font=("Segoe UI", 10, "bold"), background=PANEL_ALT, foreground=TEXT, borderwidth=0)
        style.map("TButton", background=[("active", "#374151"), ("disabled", "#1f2937")], foreground=[("disabled", "#6b7280")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#052e16")
        style.map("Accent.TButton", background=[("active", ACCENT_DARK), ("disabled", "#14532d")], foreground=[("disabled", "#86efac")])
        style.configure("TEntry", padding=8, insertcolor=TEXT)
        style.configure("Treeview", background=ENTRY_BG, fieldbackground=ENTRY_BG, foreground=TEXT, rowheight=30, borderwidth=0)
        style.map("Treeview", background=[("selected", "#1d4ed8")], foreground=[("selected", "white")])
        style.configure("Treeview.Heading", background=PANEL_ALT, foreground=TEXT, font=("Segoe UI", 9, "bold"), relief="flat")
        style.map("Treeview.Heading", background=[("active", "#374151")])
        style.configure("Horizontal.TProgressbar", troughcolor=ENTRY_BG, background=ACCENT, bordercolor=ENTRY_BG, lightcolor=ACCENT, darkcolor=ACCENT)

    def _build_ui(self):
        outer = ttk.Frame(self, padding=20)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 16))
        tk.Label(header, text=APP_TITLE, bg=BG, fg=TEXT, font=("Segoe UI", 26, "bold")).pack(anchor="w")
        tk.Label(header, text=APP_SUBTITLE, bg=BG, fg=MUTED, font=("Segoe UI", 11)).pack(anchor="w", pady=(2, 0))

        warning = tk.Label(
            outer,
            text="⚠  This will erase the selected USB device completely. Verify the target before flashing.",
            bg="#3f1d1d",
            fg="#fecaca",
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=10,
            anchor="w",
            justify="left",
        )
        warning.pack(fill="x", pady=(0, 14))

        content = ttk.Frame(outer)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.rowconfigure(2, weight=1)

        iso_card = ttk.LabelFrame(content, text="1. ISO Image", style="Card.TLabelframe", padding=12)
        iso_card.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        iso_card.columnconfigure(0, weight=1)
        iso_entry = ttk.Entry(iso_card, textvariable=self.iso_var)
        iso_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(iso_card, text="Browse", command=self.browse_iso).grid(row=0, column=1)
        ttk.Label(iso_card, text="Select a Linux .iso image to write.", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        confirm_card = ttk.LabelFrame(content, text="3. Confirm Target", style="Card.TLabelframe", padding=12)
        confirm_card.grid(row=0, column=1, sticky="ew", pady=(0, 12))
        confirm_card.columnconfigure(0, weight=1)
        ttk.Label(confirm_card, text="Type the device path exactly (e.g. /dev/sdb):", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        self.confirm_entry = ttk.Entry(confirm_card, textvariable=self.confirm_var)
        self.confirm_entry.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(confirm_card, text="This confirmation is required before flashing.", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))

        dev_card = ttk.LabelFrame(content, text="2. Target USB Device", style="Card.TLabelframe", padding=12)
        dev_card.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 12))
        dev_card.columnconfigure(0, weight=1)
        dev_card.rowconfigure(0, weight=1)

        cols = ("path", "size", "model", "tran", "label")
        self.tree = ttk.Treeview(dev_card, columns=cols, show="headings", height=5)
        self.tree.heading("path", text="Device")
        self.tree.heading("size", text="Size")
        self.tree.heading("model", text="Model")
        self.tree.heading("tran", text="Transport")
        self.tree.heading("label", text="Partitions / Labels")
        self.tree.column("path", width=130, anchor="w")
        self.tree.column("size", width=90, anchor="w")
        self.tree.column("model", width=280, anchor="w")
        self.tree.column("tran", width=90, anchor="w")
        self.tree.column("label", width=280, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_device_select)

        dev_scroll = ttk.Scrollbar(dev_card, orient="vertical", command=self.tree.yview)
        dev_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=dev_scroll.set)

        dev_footer = ttk.Frame(dev_card, style="Panel.TFrame")
        dev_footer.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        dev_footer.columnconfigure(0, weight=1)
        self.selected_label = ttk.Label(dev_footer, textvariable=self.device_var, style="Panel.TLabel", font=("Segoe UI", 10, "bold"))
        self.selected_label.grid(row=0, column=0, sticky="w")
        ttk.Button(dev_footer, text="Refresh Devices", command=self.refresh_devices).grid(row=0, column=1, sticky="e")

        log_card = ttk.LabelFrame(content, text="Progress / Log", style="Card.TLabelframe", padding=12)
        log_card.grid(row=2, column=0, columnspan=2, sticky="nsew")
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(1, weight=1)

        self.progress = ttk.Progressbar(log_card, mode="indeterminate")
        self.progress.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        self.log = scrolledtext.ScrolledText(
            log_card, height=10, wrap="word", bg=ENTRY_BG, fg=TEXT, insertbackground=TEXT,
            relief="flat", borderwidth=0, font=("Consolas", 10), selectbackground="#1d4ed8"
        )
        self.log.grid(row=1, column=0, sticky="nsew")
        self.log.configure(state="disabled")

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(14, 0))
        self.flash_btn = ttk.Button(actions, text="Flash ISO to USB", style="Accent.TButton", command=self.start_flash)
        self.flash_btn.pack(side="left")
        ttk.Button(actions, text="Quit", command=self.on_quit).pack(side="right")

        status_bar = tk.Label(outer, textvariable=self.status_var, bg=PANEL_ALT, fg=TEXT, anchor="w", padx=12, pady=8, font=("Segoe UI", 10))
        status_bar.pack(fill="x", pady=(12, 0))

    def log_line(self, msg):
        self.log_queue.put(msg)

    def _drain_log_queue(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log.configure(state="normal")
                self.log.insert("end", msg + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(100, self._drain_log_queue)

    def browse_iso(self):
        path = filedialog.askopenfilename(
            title="Select ISO image",
            filetypes=[("ISO images", "*.iso"), ("All files", "*")],
        )
        if path:
            self.iso_var.set(path)
            self.status_var.set(f"Selected ISO: {path}")

    def refresh_devices(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.devices = []
        try:
            self.devices = list_usb_disks()
        except Exception as e:
            messagebox.showerror("Device scan failed", str(e))
            return

        for dev in self.devices:
            path = dev.get("path") or f"/dev/{dev.get('name')}"
            size = fmt_size(dev.get("size", 0))
            model = " ".join(filter(None, [(dev.get("vendor") or "").strip(), (dev.get("model") or "").strip()])).strip() or "(unknown)"
            tran = (dev.get("tran") or ("usb" if str(dev.get("rm")).lower() in ("1", "true") else "?")).upper()
            parts = device_partitions(dev)
            labels = []
            for p in parts:
                lbl = p.get("label") or p.get("fstype") or p.get("name")
                if lbl:
                    labels.append(str(lbl))
            label = ", ".join(labels[:4]) if labels else "—"
            self.tree.insert("", "end", iid=path, values=(path, size, model, tran, label))

        if not self.devices:
            self.device_var.set("No removable USB disks detected")
            self.status_var.set("No removable USB disks detected. Insert a USB drive and refresh.")
        else:
            self.device_var.set("Select a target USB device")
            self.status_var.set(f"Found {len(self.devices)} removable USB disk(s).")

    def on_device_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        path = sel[0]
        self.device_var.set(f"Selected target: {path}")
        self.confirm_var.set("")

    def selected_device(self):
        sel = self.tree.selection()
        if not sel:
            return None
        path = sel[0]
        for dev in self.devices:
            dev_path = dev.get("path") or f"/dev/{dev.get('name')}"
            if dev_path == path:
                return dev
        return None

    def on_quit(self):
        if self.flashing:
            messagebox.showwarning("Busy", "A flash operation is in progress.")
            return
        self.destroy()

    def start_flash(self):
        if self.flashing:
            return
        iso = self.iso_var.get().strip()
        dev = self.selected_device()
        if not iso:
            messagebox.showerror("Missing ISO", "Select an ISO image.")
            return
        if not os.path.isfile(iso):
            messagebox.showerror("Invalid ISO", f"ISO file not found:\n{iso}")
            return
        if not dev:
            messagebox.showerror("Missing device", "Select a target USB device.")
            return
        dev_path = dev.get("path") or f"/dev/{dev.get('name')}"
        confirm = self.confirm_var.get().strip()
        if confirm != dev_path:
            messagebox.showerror("Confirmation required", f"Type the exact device path to confirm: {dev_path}")
            return

        size = fmt_size(dev.get("size", 0))
        model = " ".join(filter(None, [(dev.get("vendor") or "").strip(), (dev.get("model") or "").strip()])).strip() or "(unknown model)"
        msg = (
            f"This will ERASE ALL DATA on:\n\n"
            f"  {dev_path}  ({size}, {model})\n\n"
            f"and write:\n\n"
            f"  {iso}\n\n"
            f"Are you absolutely sure?"
        )
        if not messagebox.askyesno("Confirm flash", msg, icon="warning"):
            return

        self.flashing = True
        self.flash_btn.config(state="disabled")
        self.progress.start(10)
        self.status_var.set(f"Flashing {os.path.basename(iso)} -> {dev_path} ...")
        self.log_line("")
        self.log_line(f"=== Flash started: {iso} -> {dev_path} ===")
        self.flash_thread = threading.Thread(target=self._flash_worker, args=(iso, dev), daemon=True)
        self.flash_thread.start()

    def _flash_worker(self, iso, dev):
        dev_path = dev.get("path") or f"/dev/{dev.get('name')}"
        try:
            self._unmount_device(dev)
            self._run_dd(iso, dev_path)
            self._sync_device()
            self.log_queue.put("=== Flash completed successfully ===")
            self.after(0, lambda: self._flash_done(True, f"Flash completed: {dev_path}"))
        except Exception as e:
            self.log_queue.put(f"ERROR: {e}")
            self.after(0, lambda: self._flash_done(False, str(e)))

    def _unmount_device(self, dev):
        parts = device_partitions(dev)
        if not parts:
            self.log_line("No partitions to unmount.")
            return
        for p in parts:
            ppath = p.get("path") or f"/dev/{p.get('name')}"
            mnt = p.get("mountpoint")
            if not mnt:
                continue
            self.log_line(f"Unmounting {ppath} ({mnt})...")
            proc = run_cmd(["umount", ppath])
            if proc.returncode != 0:
                raise RuntimeError(f"Failed to unmount {ppath}: {proc.stderr.strip() or proc.stdout.strip()}")

    def _run_dd(self, iso, dev_path):
        dd_cmd = [
            "dd",
            f"if={iso}",
            f"of={dev_path}",
            "bs=4M",
            "status=progress",
            "conv=fsync",
        ]
        self.log_line("Running: " + " ".join(dd_cmd))

        proc = subprocess.Popen(
            dd_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        assert proc.stderr is not None
        for line in proc.stderr:
            line = line.rstrip()
            if line:
                self.log_queue.put(line)

        stdout = ""
        if proc.stdout:
            stdout = proc.stdout.read().strip()
            if stdout:
                self.log_queue.put(stdout)

        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"dd failed with exit code {rc}")

    def _sync_device(self):
        self.log_line("Syncing...")
        proc = run_cmd(["sync"])
        if proc.returncode != 0:
            self.log_line(f"sync warning: {proc.stderr.strip() or proc.stdout.strip()}")

    def _flash_done(self, ok, message):
        self.flashing = False
        self.flash_btn.config(state="normal")
        self.progress.stop()
        if ok:
            self.status_var.set(message)
            messagebox.showinfo("Success", message)
        else:
            self.status_var.set("Flash failed.")
            messagebox.showerror("Flash failed", message)


def main():
    if os.geteuid() != 0:
        raise SystemExit("This program must be run with sudo/root. Example: sudo python3 usb_iso_flasher.py")

    for cmd in ["lsblk", "dd", "sync", "umount"]:
        if not shutil.which(cmd):
            raise SystemExit(f"Required command not found: {cmd}")
    app = FlasherApp()
    app.mainloop()


if __name__ == "__main__":
    main()
