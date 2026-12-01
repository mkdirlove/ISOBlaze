#!/usr/bin/env python3
"""Modern GUI USB ISO flasher using dd.

Must be run as root/sudo.
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image


APP_TITLE = "ISOBlaze"
APP_SUBTITLE = "A modern Linux ISO-to-USB flasher powered by dd"
ACCENT = "#22c55e"
ACCENT_HOVER = "#16a34a"
DANGER_BG = "#3f1d1d"
DANGER_FG = "#fecaca"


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


class FlasherApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        self.title(APP_TITLE)
        self.geometry("1020x760")
        self.minsize(920, 680)

        self.iso_var = ctk.StringVar()
        self.device_var = ctk.StringVar(value="No device selected")
        self.status_var = ctk.StringVar(value="Ready. Select an ISO and a USB device.")
        self.confirm_var = ctk.StringVar()
        self.devices = []
        self.log_queue = queue.Queue()
        self.flash_thread = None
        self.flashing = False
        self._logo_img = None
        self._logo_ctk = None

        self._setup_tree_style()
        self._build_ui()
        self.refresh_devices()
        self.after(100, self._drain_log_queue)

    def _setup_tree_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        bg = "#1a1a1a"
        panel = "#242424"
        entry = "#111111"
        text = "#e5e7eb"
        style.configure("Treeview", background=entry, fieldbackground=entry, foreground=text, rowheight=30, borderwidth=0)
        style.map("Treeview", background=[("selected", "#1d4ed8")], foreground=[("selected", "white")])
        style.configure("Treeview.Heading", background=panel, foreground=text, font=("Segoe UI", 10, "bold"), relief="flat")
        style.map("Treeview.Heading", background=[("active", "#333333")])

    def _load_logo(self):
        candidates = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "isoblaze.png"),
            "/usr/local/lib/isoblaze/isoblaze.png",
            "/usr/local/share/icons/hicolor/128x128/apps/isoblaze.png",
        ]
        for path in candidates:
            if os.path.isfile(path):
                try:
                    img = Image.open(path).convert("RGBA")
                    self._logo_img = tk.PhotoImage(file=path)
                    self._logo_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(64, 64))
                    return True
                except Exception:
                    continue
        return False

    def _build_ui(self):
        self._load_logo()
        if self._logo_img:
            try:
                self.iconphoto(False, self._logo_img)
            except Exception:
                pass

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=20, pady=20)

        header = ctk.CTkFrame(outer, fg_color="transparent")
        header.pack(fill="x", pady=(0, 16))
        if self._logo_ctk:
            ctk.CTkLabel(header, image=self._logo_ctk, text="").pack(side="left", padx=(0, 14))
        title_wrap = ctk.CTkFrame(header, fg_color="transparent")
        title_wrap.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_wrap, text=APP_TITLE, font=ctk.CTkFont(size=30, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(title_wrap, text=APP_SUBTITLE, font=ctk.CTkFont(size=13), text_color="#9ca3af").pack(anchor="w", pady=(2, 0))

        warning = ctk.CTkLabel(
            outer,
            text="⚠  This will erase the selected USB device completely. Verify the target before flashing.",
            fg_color=DANGER_BG,
            text_color=DANGER_FG,
            corner_radius=8,
            padx=12,
            pady=10,
            anchor="w",
            justify="left",
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        warning.pack(fill="x", pady=(0, 14))

        content = ctk.CTkFrame(outer, fg_color="transparent")
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=3)
        content.grid_columnconfigure(1, weight=2)
        content.grid_rowconfigure(2, weight=1)

        iso_card = ctk.CTkFrame(content, corner_radius=10)
        iso_card.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        iso_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(iso_card, text="1. ISO Image", font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))
        iso_entry = ctk.CTkEntry(iso_card, textvariable=self.iso_var, height=36)
        iso_entry.grid(row=1, column=0, sticky="ew", padx=(12, 8), pady=(0, 4))
        ctk.CTkButton(iso_card, text="Browse", width=100, command=self.browse_iso).grid(row=1, column=1, padx=(0, 12), pady=(0, 4))
        ctk.CTkLabel(iso_card, text="Select a Linux .iso image to write.", text_color="#9ca3af").grid(row=2, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 12))

        confirm_card = ctk.CTkFrame(content, corner_radius=10)
        confirm_card.grid(row=0, column=1, sticky="nsew", pady=(0, 12))
        confirm_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(confirm_card, text="3. Confirm Target", font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))
        ctk.CTkLabel(confirm_card, text="Type the device path exactly (e.g. /dev/sdb):", text_color="#d1d5db").grid(row=1, column=0, sticky="w", padx=12)
        self.confirm_entry = ctk.CTkEntry(confirm_card, textvariable=self.confirm_var, height=36)
        self.confirm_entry.grid(row=2, column=0, sticky="ew", padx=12, pady=(8, 4))
        ctk.CTkLabel(confirm_card, text="This confirmation is required before flashing.", text_color="#9ca3af").grid(row=3, column=0, sticky="w", padx=12, pady=(0, 12))

        dev_card = ctk.CTkFrame(content, corner_radius=10)
        dev_card.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 12))
        dev_card.grid_columnconfigure(0, weight=1)
        dev_card.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(dev_card, text="2. Target USB Device", font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))

        tree_wrap = ctk.CTkFrame(dev_card, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=12)
        tree_wrap.grid_columnconfigure(0, weight=1)
        tree_wrap.grid_rowconfigure(0, weight=1)

        cols = ("path", "size", "model", "tran", "label")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", height=5)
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

        dev_scroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        dev_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=dev_scroll.set)

        dev_footer = ctk.CTkFrame(dev_card, fg_color="transparent")
        dev_footer.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=12)
        dev_footer.grid_columnconfigure(0, weight=1)
        self.selected_label = ctk.CTkLabel(dev_footer, textvariable=self.device_var, font=ctk.CTkFont(size=12, weight="bold"))
        self.selected_label.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(dev_footer, text="Refresh Devices", width=140, command=self.refresh_devices).grid(row=0, column=1, sticky="e")

        log_card = ctk.CTkFrame(content, corner_radius=10)
        log_card.grid(row=2, column=0, columnspan=2, sticky="nsew")
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(log_card, text="Progress / Log", font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))

        self.progress = ctk.CTkProgressBar(log_card, mode="indeterminate")
        self.progress.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))
        self.progress.set(0)

        self.log = ctk.CTkTextbox(log_card, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.log.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self.log.configure(state="disabled")

        actions = ctk.CTkFrame(outer, fg_color="transparent")
        actions.pack(fill="x", pady=(14, 0))
        self.flash_btn = ctk.CTkButton(actions, text="Flash ISO to USB", fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#052e16", font=ctk.CTkFont(size=13, weight="bold"), height=40, command=self.start_flash)
        self.flash_btn.pack(side="left")
        ctk.CTkButton(actions, text="Quit", width=100, height=40, fg_color="#374151", hover_color="#4b5563", command=self.on_quit).pack(side="right")

        status_bar = ctk.CTkLabel(outer, textvariable=self.status_var, anchor="w", padx=12, pady=8, corner_radius=8, fg_color="#242424")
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
        self.flash_btn.configure(state="disabled")
        self.progress.start()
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
        self.flash_btn.configure(state="normal")
        self.progress.stop()
        self.progress.set(0)
        if ok:
            self.status_var.set(message)
            messagebox.showinfo("Success", message)
        else:
            self.status_var.set("Flash failed.")
            messagebox.showerror("Flash failed", message)


def main():
    if os.geteuid() != 0:
        raise SystemExit("This program must be run with sudo/root. Example: sudo python3 isoblaze.py")

    for cmd in ["lsblk", "dd", "sync", "umount"]:
        if not shutil.which(cmd):
            raise SystemExit(f"Required command not found: {cmd}")
    app = FlasherApp()
    app.mainloop()


if __name__ == "__main__":
    main()
